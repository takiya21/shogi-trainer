"""USIエンジンとの通信。NNUE系もDL系も同じ窓口で使う。"""
import queue
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .score import Score

SCORE_RE = re.compile(r" score (cp|mate) (\S+)( lowerbound| upperbound)?")


@dataclass
class Line:
    score: Score
    pv: list
    depth: int
    exact: bool = True
    nodes: int = 0


@dataclass
class Result:
    bestmove: str
    lines: list = field(default_factory=list)      # 良い順(手番側から見た値)
    history: list = field(default_factory=list)    # [(深さ, 最善手)]


def parse_info(text):
    """info行 → (multipv番号, Line)。評価値や読み筋がなければ None。"""
    m = SCORE_RE.search(text)
    if not text.startswith("info ") or not m or " pv " not in text:
        return None
    head, pv = text.split(" pv ", 1)
    num = lambda key, d: int(x.group(1)) if (x := re.search(rf" {key} (\d+)", head)) else d
    return num("multipv", 1), Line(Score.from_usi(m[1], m[2]), pv.split(), num("depth", 0), not m[3], num("nodes", 0))


class Engine:
    def __init__(self, path, options=None, start_timeout=120):
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"エンジンがありません: {path}")
        self.proc = subprocess.Popen([str(self.path)], cwd=self.path.parent, text=True, bufsize=1,
                                     encoding="utf-8", errors="replace", stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.q = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.send("usi")
            lines = self._until("usiok", 30)
            self.name = next((l[8:].strip() for l in lines if l.startswith("id name")), "?")
            self.options = {l.split()[2] for l in lines if l.startswith("option name ")}
            unknown = set(options or {}) - self.options
            if unknown:
                raise ValueError(f"エンジンにない設定: {sorted(unknown)}")
            for k, v in (options or {}).items():
                self.send(f"setoption name {k} value {v}")
            self.send("isready")
            self._until("readyok", start_timeout)
            self.send("usinewgame")
        except BaseException:
            self.close()
            raise

    def _read(self):
        for line in self.proc.stdout:
            self.q.put(line.rstrip())
        self.q.put(None)

    def send(self, s):
        self.proc.stdin.write(s + "\n")
        self.proc.stdin.flush()

    def _until(self, prefix, timeout):
        end, out = time.monotonic() + timeout, []
        while True:
            try:
                line = self.q.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                raise TimeoutError(f"エンジンの応答がありません({prefix})") from None
            if line is None:
                raise RuntimeError(f"エンジンが終了しました: {out[-3:]}")
            out.append(line)
            if line.startswith(prefix):
                return out

    def analyze(self, start_sfen, moves, ms, multipv=1):
        self.send(f"setoption name MultiPV value {multipv}")
        self.send(f"position sfen {start_sfen}" + (" moves " + " ".join(moves) if moves else ""))
        self.send(f"go movetime {ms}")
        return self.collect(self._until("bestmove", ms / 1000 + 60))

    @staticmethod
    def collect(output):
        best, history = {}, []
        for text in output:
            parsed = parse_info(text)
            if not parsed:
                continue
            n, line = parsed
            if line.exact or n not in best:   # 確定値を優先する
                best[n] = line
            if n == 1 and line.exact:
                history.append((line.depth, line.pv[0]))
        lines, seen = [], set()
        for n in sorted(best):
            if best[n].pv[0] not in seen:
                seen.add(best[n].pv[0])
                lines.append(best[n])
        return Result(output[-1].split()[1], lines, history)

    def close(self):
        if self.proc.poll() is None:
            try:
                self.send("quit")
                self.proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
