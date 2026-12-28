import http.client
import json
import queue
import threading
from http.server import ThreadingHTTPServer

import cshogi
import pytest

from shogi_trainer import batch, kifu, study
from shogi_trainer.score import Score
from shogi_trainer.usi import Line, Result

START = cshogi.STARTING_SFEN


class FakeEngine:
    """go infinite の間、手番側から見て +200 と答え続けるエンジン。"""
    made = 0

    def __init__(self):
        FakeEngine.made += 1
        self.q, self.sent = queue.Queue(), []

    def send(self, s):
        self.sent.append(s)
        if s.startswith("position"):
            self.pv = "3c3d" if len(s.split(" moves ")) > 1 else "7g7f"
        if s == "go infinite":
            self.q.put(f"info depth 9 multipv 1 score cp 200 nodes 1000 pv {self.pv}")

    def analyze(self, sfen, moves, ms):
        return Result("", [Line(Score("cp", 100 + len(moves)), ["x"], 9)])

    def _until(self, prefix, timeout):
        assert self.sent[-1] == "stop"

    def close(self):
        self.sent.append("quit")


@pytest.fixture
def analyzer():
    a = study.Analyzer(FakeEngine, 600)
    yield a
    a.close()


def first_lines(q):
    while True:
        m = q.get(timeout=5)
        if m.get("lines"):
            return m


def test_values_are_always_seen_from_sente(analyzer):
    a = first_lines(analyzer.watch(START, []))["lines"][0]
    b = first_lines(analyzer.watch(START, ["7g7f"]))["lines"][0]
    assert (a["score"]["value"], b["score"]["value"]) == (200, -200)
    assert a["winrate"] > .5 > b["winrate"]
    assert (a["pv_ja"], b["pv_ja"]) == (["▲７六歩"], ["△３四歩"])


def test_mate_is_seen_from_sente():
    b = cshogi.Board(START)
    b.push_usi("7g7f")
    (l,) = study.report({1: Line(Score("mate", 5, True), ["3c3d"], 9)}, b, 600)
    assert l["score"] == {"kind": "mate", "ply": 5, "winning": False} and l["winrate"] == 0


def test_scan_fills_the_graph_from_sente_side(analyzer):
    q = analyzer.watch(START, ["7g7f", "3c3d"], 1)
    got = []
    while (m := q.get(timeout=5))["state"] != "done":
        got.append(m)
    assert [(m["ply"], m["score"]["value"]) for m in got if m["state"] == "scan"] == [(1, -101), (2, 102)]


@pytest.mark.parametrize("side,want", [(cshogi.BLACK, [50, -300]), (cshogi.WHITE, [-50, 300])])
def test_saved_evals_are_seen_from_sente(tmp_path, side, want):
    g = kifu.Game(START, ["7g7f"], side, None)
    assert study.saved_evals(g, tmp_path, 600) is None
    evals = [{"kind": "cp", "value": v, "winrate": .5} for v in (50, -300)]      # 自分から見た値
    batch.save(tmp_path / batch.out_name(g), {"game": {"my_side": "sente" if side == cshogi.BLACK else "gote", "evals": evals}})
    assert [e["score"]["value"] for e in study.saved_evals(g, tmp_path, 600)] == want


def test_new_position_takes_over_and_leaving_stops(analyzer):
    q1 = analyzer.watch(START, [])
    first_lines(q1)
    q2 = analyzer.watch(START, ["7g7f"])
    first_lines(q2)
    states = []
    while not q1.empty():
        states.append(q1.get()["state"])
    assert "taken" in states
    analyzer.leave(q1)                    # 古い画面が閉じても、新しい解析は止めない
    assert analyzer.want is not None
    analyzer.leave(q2)
    while q2.get(timeout=5)["state"] != "done":
        pass
    assert analyzer.engine.sent[-1] == "stop" and analyzer.engine.sent.count("go infinite") == 2


@pytest.mark.parametrize("sfen,moves", [
    ("x", []), (START, ["7g7e"]), (START, ["7g7f\nquit"]), (START + "\nquit", []),
    ("9/9/9/9/9/9/9/9/9 b - 1", []), ("4k4/9/9/9/9/9/9/9/4K3 b - 1", ["5i5h", "5i5h"]),
    ("4k4/4R4/9/9/9/9/9/9/4K4 b - 1", [])])
def test_bad_positions_never_reach_the_engine(sfen, moves):
    with pytest.raises(ValueError):
        study.read_position(sfen, moves)


def test_pasted_text():
    kif = "手合割：平手\n先手：ひみつ\n後手：相手\n   1 ７六歩(77)\n   2 ３四歩(33)\n"
    r = study.parse_text(kif)
    assert r["moves"] == ["7g7f", "3c3d"] and "ひみつ" not in str(r)
    assert study.parse_text("▲７六歩 △３四歩")["moves"] == ["7g7f", "3c3d"]
    with pytest.raises(ValueError):
        study.parse_text("こんにちは")


@pytest.fixture
def server(analyzer, tmp_path):
    (tmp_path / "ひみつ_20261228_0123.kif").write_text("先手：自分\n後手：ひみつ\n   1 ７六歩(77)\n", "utf-8")
    s = ThreadingHTTPServer(("127.0.0.1", 0), study.make_handler(analyzer, study.Games(tmp_path, ["自分"]), "M"))
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


def get(port, path, **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", path, headers={k.replace("_", "-"): v for k, v in headers.items()})
    r = c.getresponse()
    return r.status, r.read().decode()


def test_games_hide_names(server):
    code, body = get(server, "/api/games")
    (g,) = json.loads(body)["games"]
    assert code == 200 and "ひみつ" not in body
    assert (g["date"], g["side"], g["plies"]) == ("2026/12/28 01:23", "b", 1)
    assert json.loads(get(server, "/api/game?id=" + g["id"])[1])["moves"] == ["7g7f"]


def test_only_own_addresses_and_pages(server):
    assert get(server, "/study/", Host="mypc.tail1234.ts.net")[0] == 200
    assert get(server, "/", Host="evil.example")[0] == 403
    assert get(server, "/api/games", Sec_Fetch_Site="cross-site")[0] == 403
    assert get(server, "/study/?sfen=x", Sec_Fetch_Site="cross-site")[0] == 200       # 問題サイトのリンクからは開ける
    assert get(server, "/")[0] == 302
    assert get(server, "/config.local.toml")[0] == get(server, "/study/../config.local.toml")[0] == 404


def test_stream_ends_when_another_screen_takes_over(server, analyzer):
    c = http.client.HTTPConnection("127.0.0.1", server, timeout=5)
    c.request("GET", "/api/analyze?moves=7g7f")
    r = c.getresponse()
    assert r.status == 200 and r.readline().startswith(b"data: ")
    analyzer.watch(START, [])
    assert '"taken"' in r.read().decode()
    assert get(server, "/api/analyze?moves=7g7e")[0] == 400
