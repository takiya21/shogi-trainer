import json

import cshogi

from shogi_trainer import config, kifu, pipeline
from shogi_trainer.score import Score
from shogi_trainer.usi import Line, Result

CFG = config.load(config.ROOT / "config.toml")
MOVES = ["7g7f", "3c3d", "2g2f", "8c8d"]


class FakeEngine:
    """手番側から見た値を返す偽エンジン。後手の2手目(3c3d)だけが悪手になる。"""
    # 後手から見た、i手指した後の評価値
    gote_view = [0, 0, -800, -800, -800]

    def __init__(self):
        self.calls = []

    def analyze(self, start, moves, ms, multipv=1):
        self.calls.append((len(moves), multipv))
        v = self.gote_view[len(moves)]
        v = v if len(moves) % 2 else -v     # 手番側の視点に直す
        lines = [Line(Score("cp", v), ["8c8d" if len(moves) % 2 else "2g2f"], 10)]
        if multipv > 1:
            lines.append(Line(Score("cp", v - 400), ["1c1d"], 10))
        return Result(lines[0].pv[0], lines, [(10, lines[0].pv[0])])


def game(side):
    return kifu.Game(cshogi.STARTING_SFEN, MOVES, side, cshogi.BLACK, ("ひみつの名前A", "ひみつの名前B"))


def test_only_my_blunder_becomes_a_problem():
    r = pipeline.run(game(cshogi.WHITE), FakeEngine(), CFG, "fake", 600)
    (p,) = r["problems"]
    assert (p["ply"], p["turn"], p["answer"], p["played"]["move"]) == (2, "gote", "8c8d", "3c3d")
    assert p["played"]["score"] == {"kind": "cp", "value": -800}      # 自分(後手)から見て悪い
    assert [e["value"] for e in r["game"]["evals"]] == FakeEngine.gote_view
    assert r["game"]["result"] == "loss"


def test_opponents_blunder_is_not_a_problem():
    r = pipeline.run(game(cshogi.BLACK), FakeEngine(), CFG, "fake", 600)
    assert r["problems"] == []
    assert [e["value"] for e in r["game"]["evals"]] == [-v for v in FakeEngine.gote_view]


def test_names_never_appear_in_output():
    r = pipeline.run(game(cshogi.WHITE), FakeEngine(), CFG, "fake", 600)
    assert "ひみつ" not in json.dumps(r, ensure_ascii=False)


def test_reselect_adds_problems_without_reanalyzing_known_ones():
    new = pipeline.run(game(cshogi.WHITE), FakeEngine(), CFG, "fake", 600)
    want = json.loads(json.dumps(new["problems"]))
    old = json.loads(json.dumps(new))
    old.update(version=2, problems=[])
    old["stats"]["rejected"] = [{"ply": 2, "reason": "次善手との差が小さい"}]
    e = FakeEngine()
    r = pipeline.reselect(old, e, CFG, 600)
    assert r["problems"] == want and r["version"] == pipeline.VERSION and r["stats"]["rejected"] == []
    assert e.calls[0] == (1, 3)              # 外していた局面だけを調べる
    e = FakeEngine()
    assert pipeline.reselect(r, e, CFG, 600)["problems"] == want and e.calls == []


def test_reselect_keeps_lost_positions_out():
    r = pipeline.run(game(cshogi.WHITE), FakeEngine(), CFG, "fake", 600)
    r.update(problems=[])
    r["stats"]["rejected"] = [{"ply": 2, "reason": pipeline.next_move.LOST}]
    e = FakeEngine()
    assert pipeline.reselect(r, e, CFG, 600)["problems"] == [] and e.calls == []
