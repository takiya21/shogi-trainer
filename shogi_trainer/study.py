"""スマホなどのブラウザから使う研究サイト。このPCのエンジンで読み続け、結果をその場で送る。

使い方: python -m shogi_trainer.study   → http://localhost:18480/
待ち受けはこのPCの中だけ。ほかの機器には Tailscale の serve で、自分の機器にだけ公開する。
"""
import argparse
import hashlib
import json
import queue
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import cshogi
from cshogi import Board

from . import batch, config, kifu
from .make import Maker
from .pipeline import ja
from .score import Score
from .usi import Engine, parse_info

PV_MAX = 15
MULTIPV = 3
SCAN_MS = 500             # グラフを作るときの1局面の時間
MAKE_SCAN_MS = 2000       # 問題を作るときに全局面を調べる、1局面の時間
SEND_EVERY = 0.25         # 画面へ送る間隔(秒)
MOVE_RE = re.compile(r"(?:[1-9][a-i][1-9][a-i]\+?|[PLNSGBR]\*[1-9][a-i])")
SFEN_RE = re.compile(r"[1-9+PLNSGBRKplnsgbrk/]{17,120} [bw] (?:-|[0-9PLNSGBRplnsgbr]{1,40})(?: \d{1,4})?")


def read_position(sfen, moves):
    """画面から届いた局面を検査して Board にする。エンジンには検査を通ったものだけを渡す。"""
    if sfen in ("", "startpos"):
        sfen = cshogi.STARTING_SFEN
    if not SFEN_RE.fullmatch(sfen):
        raise ValueError("局面を読めません")
    rows = sfen.split()[0].split("/")
    width = lambda r: sum(int(c) if c.isdigit() else 1 for c in r.replace("+", ""))
    if len(rows) != 9 or any(width(r) != 9 for r in rows) or re.search(r"\+(?![PLNSBRplnsbr])", sfen):
        raise ValueError("局面を読めません")
    if sfen.split()[0].count("K") != 1 or sfen.split()[0].count("k") != 1:
        raise ValueError("玉が両方ある局面だけを解析できます")
    other = sfen.split()
    other[1] = "w" if other[1] == "b" else "b"
    if Board(" ".join(other)).is_check():
        raise ValueError("手番でない側の玉に王手がかかっています")
    if len(moves) > 1000:
        raise ValueError("手数が多すぎます")
    b = Board(sfen)
    for i, m in enumerate(moves, 1):
        if not MOVE_RE.fullmatch(m) or not b.is_legal(b.move_from_usi(m)):
            raise ValueError(f"{i}手目を指せません")
        b.push_usi(m)
    return sfen, b


def point(score, scale):
    return {"score": score.to_json(), "winrate": round(score.winrate(scale), 4)}


def saved_evals(game, out, scale):
    """解析済みの棋譜なら、全局面の評価値を先手から見た値で返す。なければ None。"""
    f = out / batch.out_name(game)
    if not f.exists():
        return None
    g = json.loads(f.read_text("utf-8"))["game"]      # 保存してあるのは自分から見た値
    mine = cshogi.BLACK if g["my_side"] == "sente" else cshogi.WHITE
    return [point(Score.from_json(e).for_side(mine, cshogi.BLACK), scale) for e in g["evals"]]


def report(best, board, scale):
    """エンジンの候補を画面用に直す。評価値と勝率は、いつも先手から見た値にそろえる。"""
    out, seen, sfen = [], set(), board.sfen()
    for n in sorted(best):
        l = best[n]
        if l.pv[0] in seen:
            continue
        seen.add(l.pv[0])
        s = l.score.for_side(board.turn, cshogi.BLACK)
        names = ja(sfen, l.pv[:PV_MAX])
        out.append({**point(s, scale), "depth": l.depth,
                    "pv": l.pv[:len(names)], "pv_ja": names})
    return out


class Analyzer:
    """エンジンを1つだけ動かす。新しい局面が来たら切り替え、見る人がいなくなったら止める。"""

    def __init__(self, make_engine, scale, limit_s=600, idle_s=600):
        self.make_engine, self.scale, self.limit_s, self.idle_s = make_engine, scale, limit_s, idle_s
        self.cond, self.want, self.engine, self.closed = threading.Condition(), None, None, False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def watch(self, sfen, moves, scan_from=None):
        """局面の解析を始め、結果が届くキューを返す。前の局面は止まる。

        scan_from を渡すと、その手数から最後まで、1局面ずつ短く調べる(グラフ用)。
        """
        sfen, board = read_position(sfen, moves)
        job = (sfen, moves, board, queue.Queue(), scan_from)
        with self.cond:
            if self.want:
                self.want[3].put({"state": "taken"})     # 別の画面・局面に切り替わった
            self.want = job
            self.cond.notify_all()
        return job[3]

    def leave(self, q):
        with self.cond:
            if self.want and self.want[3] is q:
                self.want = None
                self.cond.notify_all()

    def busy(self):
        return self.want is not None

    def close(self):
        with self.cond:
            self.closed, self.want = True, None
            self.cond.notify_all()
        self.thread.join(15)

    def _run(self):
        last = None
        while True:
            with self.cond:
                while not self.closed and (self.want is None or self.want is last):
                    if not self.cond.wait(self.idle_s) and self.want is None:
                        self._drop_engine()          # 使っていない間はメモリを空ける
                if self.closed:
                    return self._drop_engine()
                last = self.want
            try:
                self._search(last) if last[4] is None else self._scan(last)
            except Exception as e:                       # エンジンが落ちても、次の局面で起動し直す
                print(f"解析が止まりました: {e!r}", flush=True)
                self._drop_engine()
                last[3].put({"state": "error", "message": "エンジンが止まりました。もう一度解析してください。"})

    def _drop_engine(self):
        if self.engine:
            self.engine.close()
            self.engine = None

    def _start(self, out):
        if not self.engine:
            out.put({"state": "starting"})
            self.engine = self.make_engine()
        return self.engine

    def _scan(self, job):
        sfen, moves, _, out, first = job
        e, b = self._start(out), Board(sfen)
        for i in range(len(moves) + 1):
            if i >= first:
                if self.want is not job:
                    return
                if list(b.legal_moves):
                    s = e.analyze(sfen, moves[:i], SCAN_MS).lines[0].score
                else:
                    s = Score("mate", 0, False)        # 詰まされている
                out.put({"state": "scan", "ply": i, **point(s.for_side(b.turn, cshogi.BLACK), self.scale)})
            if i < len(moves):
                b.push_usi(moves[i])
        out.put({"state": "done"})

    def _search(self, job):
        sfen, moves, board, out, _ = job
        if not list(board.legal_moves):
            return out.put({"state": "mated", "lines": []})
        e = self._start(out)
        if self.want is not job:
            return
        e.send(f"setoption name MultiPV value {MULTIPV}")
        e.send(f"position sfen {sfen}" + (" moves " + " ".join(moves) if moves else ""))
        e.send("go infinite")
        best, t0, sent, fresh, running = {}, time.monotonic(), 0, False, True
        while True:
            now = time.monotonic()
            if running and (self.want is not job or now - t0 > self.limit_s):
                e.send("stop")
                e._until("bestmove", 15)
                running = False
            if fresh and (not running or now - sent > SEND_EVERY):
                nodes = max(l.nodes for l in best.values())
                out.put({"state": "thinking" if running else "done", "lines": report(best, board, self.scale),
                         "nodes": nodes, "ms": round((now - t0) * 1000)})
                sent, fresh = now, False
            elif not running:
                out.put({"state": "done"})
            if not running:
                return
            try:
                text = e.q.get(timeout=0.1)
            except queue.Empty:
                continue
            if text is None:
                raise RuntimeError("エンジンが終了しました")
            if text.startswith("bestmove"):
                running, fresh = False, bool(best)
            elif (got := parse_info(text)) and (got[1].exact or got[0] not in best):
                best[got[0]], fresh = got[1], True


def parse_text(text, names=(), evals=lambda g: None):
    """貼り付けた棋譜を読む。形式は中身から見分ける。side は、対局者名から自分の側がわかったときだけ入る。"""
    if re.search(r"^[+-]\d{4}[A-Z]{2}", text, re.M):
        ext = ".csa"
    elif re.search(r"^\s*\d+\s+(?:[１-９1-9]|同)", text, re.M):
        ext = ".kif"
    elif re.search(r"[▲△☗☖▼▽]", text):
        ext = ".ki2"
    else:
        raise ValueError("棋譜を読めません。KIF・KI2・CSA形式の文章を貼り付けてください。")
    sfen, moves, players, winner = kifu.parse(text, ext)
    mark = lambda s: None if s is None else "b" if s == cshogi.BLACK else "w"
    try:
        side = kifu.side_of(players, names)
    except ValueError:
        side = None
    date = re.search(r"(?:開始日時：|\$START_TIME:)(\d{4}/\d\d?/\d\d?(?:[ 　]+\d\d?:\d\d)?)", text)
    return {"sfen": sfen, "moves": moves, "side": mark(side), "winner": mark(winner), "date": date[1] if date else "",
            "evals": evals(kifu.Game(sfen, moves, cshogi.BLACK, winner))}


class Games:
    """保存してある棋譜の一覧。対局者名とファイル名は返さない。"""

    def __init__(self, folder, names, evals=lambda g: None):
        self.folder, self.names, self.evals, self.cache = Path(folder), names, evals, {}

    def load(self):
        out = {}
        for f in sorted(self.folder.iterdir()) if self.folder.is_dir() else []:
            if f.suffix.lower() not in batch.EXTS:
                continue
            key = (f.name, f.stat().st_mtime_ns)
            if key not in self.cache:
                try:
                    g = kifu.load(f, self.names)
                    d = re.search(r"(\d{4})(\d\d)(\d\d)(?:_(\d\d)(\d\d))?", f.name)
                    self.cache[key] = {
                        "id": hashlib.sha256(f.name.encode()).hexdigest()[:12],
                        "date": f"{d[1]}/{d[2]}/{d[3]}" + (f" {d[4]}:{d[5]}" if d[4] else "") if d else "日時なし", "plies": len(g.moves),
                        "side": "b" if g.my_side == cshogi.BLACK else "w",
                        "result": None if g.winner is None else "win" if g.winner == g.my_side else "loss",
                        "sfen": g.start_sfen, "moves": g.moves, "game": g,
                        "winner": None if g.winner is None else "b" if g.winner == cshogi.BLACK else "w"}
                except ValueError:
                    self.cache[key] = None
            if self.cache[key]:
                out[self.cache[key]["id"]] = self.cache[key]
        return out

    def get(self, id):
        g = self.load().get(id)
        return g and {**{k: v for k, v in g.items() if k != "game"}, "evals": self.evals(g["game"])}

    def list(self):
        rows = [{k: v for k, v in g.items() if k not in ("sfen", "moves", "game", "winner")} for g in self.load().values()]
        return sorted(rows, key=lambda r: r["date"], reverse=True)


# フォルダの形をそのまま見せるので、画面からは ../site/ の盤の部品を読める
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}
FILES = {f"/{f}": TYPES[Path(f).suffix] for f in (
    "study/index.html", "study/study.js", "study/line.js", "study/graph.js", "study/study.css",
    "site/shogi.js", "site/style.css", "site/font/yuji-syuku-subset.woff2")}


def allowed_host(host):
    """このPCか、自分の Tailscale の名前で開いたときだけ応じる。"""
    name = (host or "").rsplit(":", 1)[0].lower()
    return name in ("localhost", "127.0.0.1") or name.endswith(".ts.net")


def same_origin(origin, host):
    return origin is None or urlsplit(origin).netloc.lower() == (host or "").lower()


def make_handler(analyzer, games, model, maker=None):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def log_message(self, *a):
            pass

        def reply(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("" if ctype.startswith("font") else "; charset=utf-8"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def refuse(self, api):
            if not allowed_host(self.headers.get("Host")):
                return True
            # ほかのサイトのページから、解析を動かしたり棋譜を読んだりできないようにする
            return api and self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")

        def do_GET(self):
            url = urlsplit(self.path)
            if self.refuse(url.path.startswith("/api/")):
                return self.reply(403, {"error": "このアドレスからは使えません"})
            arg = lambda k: parse_qs(url.query).get(k, [""])[0]
            if url.path in ("/", "/study"):
                self.send_response(302)
                self.send_header("Location", "/study/" + (f"?{url.query}" if url.query else ""))
                self.send_header("Content-Length", "0")
                return self.end_headers()
            path = "/study/index.html" if url.path == "/study/" else url.path
            if path in FILES:
                return self.reply(200, (config.ROOT / path[1:]).read_bytes(), FILES[path])
            if url.path == "/api/games":
                return self.reply(200, {"games": games.list(), "model": model})
            if url.path == "/api/game":
                g = games.get(arg("id"))
                return self.reply(200, g) if g else self.reply(404, {"error": "棋譜がありません"})
            if url.path == "/api/make" and maker:
                return self.reply(200, maker.status())
            if url.path == "/api/analyze":
                return self.stream(arg("sfen"), arg("moves").split())
            if url.path == "/api/scan":
                return self.stream(arg("sfen"), arg("moves").split(), int(arg("from")) if arg("from").isdecimal() else 0)
            self.reply(404, {"error": "ありません"})

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if (self.refuse(True) or not same_origin(self.headers.get("Origin"), self.headers.get("Host"))
                    or self.path not in ("/api/parse", "/api/make", "/api/publish") or not 0 < size <= 200_000
                    or (self.path != "/api/parse" and not maker)):
                self.close_connection = True
                return self.reply(403, {"error": "受け付けられません"})
            text = self.rfile.read(size).decode("utf-8", "replace")
            try:
                if self.path == "/api/parse":
                    self.reply(200, parse_text(text, games.names, games.evals))
                elif self.path == "/api/make":
                    self.reply(200, self.make(json.loads(text)))
                else:
                    self.reply(200, {"count": maker.publish()})
            except Exception as e:
                if not isinstance(e, ValueError):
                    print(f"{self.path}: {e!r}", flush=True)
                self.reply(400, {"error": str(e) if isinstance(e, ValueError) and not isinstance(e, json.JSONDecodeError)
                                 else "棋譜を読めません" if self.path == "/api/parse" else "うまくいきませんでした"})

        def make(self, d):
            side = {"b": cshogi.BLACK, "w": cshogi.WHITE}
            moves = [str(m) for m in d.get("moves") or []]
            sfen, _ = read_position(str(d.get("sfen") or ""), moves)
            if sfen.split()[:3] != cshogi.STARTING_SFEN.split()[:3]:
                raise ValueError("問題を作れるのは、平手の最初から指した棋譜だけです")
            maker.add(moves, side.get(d.get("side")), side.get(d.get("winner")), str(d.get("date") or ""))
            return maker.status()

        def stream(self, sfen, moves, scan_from=None):
            try:
                q = analyzer.watch(sfen, moves, scan_from)
            except ValueError as e:
                return self.reply(400, {"error": str(e)})
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                while True:
                    try:
                        m = q.get(timeout=1)
                        self.wfile.write(f"data: {json.dumps(m, ensure_ascii=False)}\n\n".encode())
                        if m["state"] in ("taken", "done", "mated", "error"):
                            return
                    except queue.Empty:
                        self.wfile.write(b": \n\n")      # 画面が閉じられたことに気づくため
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                analyzer.leave(q)

    return Handler


def main():
    ap = argparse.ArgumentParser(prog="shogi_trainer.study")
    ap.add_argument("--port", type=int, default=18480)
    ap.add_argument("--kifu", default="/mnt/c/Data/shogi/kifu")
    a = ap.parse_args()
    cfg = config.load()
    _, ec = config.engine_config(cfg)
    analyzer = Analyzer(lambda: Engine(ec["path"], ec.get("options")), ec["winrate_scale"])
    cfg["analysis"]["scan_ms"] = MAKE_SCAN_MS
    maker = Maker(a.kifu, config.ROOT / "out", cfg, lambda: Engine(ec["path"], ec.get("options")), ec["winrate_scale"],
                  ec.get("model"), analyzer.busy)
    games = Games(a.kifu, cfg["player"]["names"], lambda g: saved_evals(g, config.ROOT / "out", ec["winrate_scale"]))
    handler = make_handler(analyzer, games, ec.get("model"), maker)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), handler)
    except OSError:
        raise SystemExit(f"もう動いています: http://localhost:{a.port}/") from None
    server.daemon_threads = True
    maker.resume()
    print(f"研究サイト: http://localhost:{a.port}/  (止めるときは Ctrl+C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        analyzer.close()
        maker.close()


if __name__ == "__main__":
    main()
