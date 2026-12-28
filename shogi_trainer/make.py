"""研究サイトで開いた棋譜を保存し、裏で解析して問題を作る。公開は、画面のボタンが押されたときだけ行う。"""
import json
import multiprocessing
import os
import queue
import re
import subprocess
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cshogi
from cshogi import KIF, Board

from . import batch, config, kifu, pipeline, site_data
from .tsume import Solver

PREFIX = "study_"            # この画面から保存した棋譜。途中で止まっても、次に起動したとき続きを作る
SITE = "site/problems.json"


def to_kif(moves, side, winner, me, date=""):
    """指し手からKIFの文章を作る。相手の名前は「相手」にし、貼り付けられた名前やコメントは残さない。"""
    names = (me, "相手") if side == cshogi.BLACK else ("相手", me)
    out = ([f"開始日時：{date}"] if date else []) + ["手合割：平手", f"先手：{names[0]}", f"後手：{names[1]}", "手数----指手---------"]
    b, prev = Board(), None
    for i, u in enumerate(moves, 1):
        m = b.move_from_usi(u)
        out.append(f"{i:4d} {KIF.move_to_kif(m, prev)}")
        b.push(m)
        prev = m
    if winner is not None:
        out.append(f"まで{len(moves)}手で{'先手' if winner == cshogi.BLACK else '後手'}の勝ち")
    return "\r\n".join(out) + "\r\n"


class Waiting:
    """研究の画面が解析している間は待つエンジン。同時に動かすと、どちらの読みも浅くなるため。"""

    def __init__(self, engine, busy, job):
        self.engine, self.busy, self.job, self.name = engine, busy, job, engine.name

    def analyze(self, *a, **k):
        while self.busy():
            self.job["paused"] = True
            if self.job.get("stop"):
                break
            time.sleep(0.5)
        self.job["paused"] = False
        if self.job.get("stop"):
            raise InterruptedError
        self.job["count"] += 1
        return self.engine.analyze(*a, **k)


_solver = None


def _init(*limits):
    global _solver
    _solver = Solver(*limits)


def _solve(sfen):
    return _solver.solve(sfen)


class OutsideSolver:
    """別のプロセスで詰みを調べる。同じプロセスで探すと、その間は研究サイトの応答が止まるため。"""

    def __init__(self, t, job):
        self.job = job
        self.pool = ProcessPoolExecutor(1, multiprocessing.get_context("spawn"), _init, (t["max_ply"], t["dfpn_nodes"], t["time_limit_s"]))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.pool.shutdown(cancel_futures=True)

    def solve(self, sfen):
        if self.job.get("stop"):
            raise InterruptedError
        return self.pool.submit(_solve, sfen).result()


class Maker:
    def __init__(self, folder, out, cfg, make_engine, scale, model, busy=lambda: False, root=config.ROOT, build=site_data.main):
        self.folder, self.out, self.root, self.build = Path(folder), Path(out), Path(root), build
        self.cfg, self.make_engine, self.scale, self.model, self.busy = cfg, make_engine, scale, model, busy
        self.names = cfg["player"]["names"]
        self.jobs, self.q, self.lock, self.closed = [], queue.Queue(), threading.Lock(), False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # --- 受け付け ---
    def add(self, moves, side, winner=None, date=""):
        if not self.names:
            raise ValueError("config.local.toml の player.names に自分の名前を書いてください")
        if side not in (cshogi.BLACK, cshogi.WHITE):
            raise ValueError("先手か後手かを選んでください")
        if len(moves) < 10:
            raise ValueError("10手以上の棋譜から作れます")
        d = re.match(r"(\d{4})/(\d\d?)/(\d\d?)(?:\D+(\d\d?):(\d\d))?", date or "")
        g = kifu.Game(cshogi.STARTING_SFEN, list(moves), side, winner)
        name = batch.out_name(g)
        with self.lock:
            if (self.out / name).exists():
                raise ValueError("この棋譜の問題は、もう作ってあります")
            if any(j["name"] == name and j["state"] in ("waiting", "running") for j in self.jobs):
                raise ValueError("この棋譜は、いま作っているところです")
            stamp = f"{int(d[1]):04}{int(d[2]):02}{int(d[3]):02}" + (f"_{int(d[4]):02}{d[5]}" if d[4] else "") if d else time.strftime("%Y%m%d")
            text = to_kif(moves, side, winner, self.names[0], d[0] if d else "")
            sfen, back, names, won = kifu.parse(text, ".kif")
            if (sfen, back, won) != (g.start_sfen, g.moves, winner) or kifu.side_of(names, self.names) != side:
                raise ValueError("棋譜を保存できませんでした")
            known = batch.pending(self.folder, self.out, self.names, lambda s: None)
            if not any(batch.out_name(k) == name for _, k in known):      # 同じ棋譜を2つ保存しない
                f = self.folder / f"{PREFIX}{stamp}-{name[5:11]}.kif"
                f.write_bytes(text.encode("cp932"))
            return self._queue(g, name, stamp)

    def resume(self):
        """前回、作り終わる前に止まった棋譜の続きを作る。"""
        if self.folder.is_dir():
            for f, g in batch.pending(self.folder, self.out, self.names, lambda s: None):
                if f.name.startswith(PREFIX):
                    self._queue(g, batch.out_name(g), re.sub(r"[-_][0-9a-f]{6}$", "", f.stem[len(PREFIX):]))

    def _queue(self, g, name, stamp):
        label = f"{stamp[:4]}/{stamp[4:6]}/{stamp[6:8]}" + (f" {stamp[9:11]}:{stamp[11:13]}" if len(stamp) > 8 else "") + f"　{len(g.moves)}手"
        job = {"name": name, "game": g, "label": label, "state": "waiting", "count": 0, "stage": "", "paused": False, "next": 0, "mate": 0}
        self.jobs.append(job)
        self.q.put(job)
        return job

    # --- 解析 ---
    def _run(self):
        while (job := self.q.get()) is not None and not self.closed:
            job["state"] = "running"
            try:
                with self.make_engine() as e, OutsideSolver(self.cfg["tsume"], job) as solver:
                    r = pipeline.run(job["game"], Waiting(e, self.busy, job), self.cfg, e.name, self.scale,
                                     lambda s, j=job: self._stage(j, s), self.model, solver)
                self.out.mkdir(exist_ok=True)
                batch.save(self.out / job["name"], r)
                self.build()
                kinds = [p["type"] for p in r["problems"] if site_data.convert(p, r)]
                job.update(state="done", next=kinds.count("next_move"), mate=kinds.count("mate"))
            except InterruptedError:
                return
            except Exception as e:
                print(f"問題を作れませんでした: {e!r}", flush=True)
                job["state"] = "error"

    @staticmethod
    def _stage(job, text):
        for key, stage in (("第1段階", "scan"), ("第2段階", "verify"), ("詰みを確認", "mate")):
            if text.startswith(key):
                job.update(stage=stage, count=0)

    def status(self):
        def message(j):
            if j["state"] == "waiting":
                return "順番を待っています"
            if j["state"] == "error":
                return "作れませんでした。もう一度試してください"
            if j["state"] == "done":
                return f"次の一手{j['next']}問、詰み{j['mate']}問ができました" if j["next"] + j["mate"] else "問題になる局面はありませんでした"
            if j["paused"]:
                return "盤の解析が終わるのを待っています"
            return {"scan": f"全局面を調べています（{j['count']}/{len(j['game'].moves) + 1}）",
                    "verify": f"悪手を詳しく調べています（{j['count']}か所目）", "mate": "詰みを調べています"}.get(j["stage"], "エンジンを起動しています")
        return {"jobs": [{"id": j["name"], "label": j["label"], "state": j["state"], "message": message(j)} for j in self.jobs[-5:]],
                "busy": any(j["state"] in ("waiting", "running") for j in self.jobs), "unpublished": self.unpublished()}

    # --- 公開 ---
    def _git(self, *a, timeout=20):
        r = subprocess.run(["git", *a], cwd=self.root, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if r.returncode:
            raise RuntimeError(f"git {a[0]}: {r.stderr.strip()[-300:]}")
        return r.stdout

    def unpublished(self):
        """公開サイトにまだない問題の数。"""
        try:
            ids = lambda s: {p["id"] for p in json.loads(s)["problems"]}
            return len(ids((self.root / SITE).read_text("utf-8")) - ids(self._git("show", f"origin/main:{SITE}")))
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            return 0

    def publish(self):
        """問題のファイルだけを公開サイトへ送る。ほかの変更は送らない。"""
        with self.lock:
            text = (self.root / SITE).read_text("utf-8")
            if any(n and n in text for n in self.names):
                raise ValueError("公開するデータに対局者名が入っているため、止めました")
            count = self.unpublished()
            try:
                if self._git("branch", "--show-current").strip() != "main":
                    raise ValueError("作業中の変更があるため、公開できません")
                if self._git("status", "--porcelain", "--", SITE).strip():
                    self._git("commit", "-m", f"問題を{count}問追加", "--", SITE)
                if set(self._git("diff", "--name-only", "origin/main", "HEAD").split()) - {SITE}:
                    raise ValueError("ほかの変更がまだ送られていないため、公開できません")
                self._git("push", "origin", "HEAD:main", timeout=60)
            except (RuntimeError, subprocess.TimeoutExpired) as e:
                print(f"公開できませんでした: {e}", flush=True)
                raise ValueError("公開サイトへ送れませんでした。PCのネット接続を確かめて、もう一度試してください") from None
            return count

    def close(self):
        self.closed = True
        for j in self.jobs:
            j["stop"] = True
        self.q.put(None)
        self.thread.join(45)
