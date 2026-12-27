import pytest

from shogi_trainer import config, next_move
from shogi_trainer.score import Score
from shogi_trainer.usi import Line

C = config.load(config.ROOT / "config.toml")["next_move"]
cp = lambda v: Score("cp", v)
mate = lambda n, w: Score("mate", n, w)


@pytest.mark.parametrize("before,after,want", [
    (cp(100), cp(80), "ok"), (cp(200), cp(-600), "blunder"), (cp(3000), cp(500), "decided"),
    (cp(-2500), cp(-4000), "decided"), (cp(0), mate(5, False), "blunder_into_mate"),
    (mate(5, True), cp(3000), "missed_mate"), (mate(5, True), mate(3, True), "mate"),
    (mate(4, False), mate(2, False), "mate"), (cp(100), cp(900), "ok")])
def test_classify(before, after, want):
    assert next_move.classify(before, after, C, 600)[0] == want


def test_threshold_is_configurable():
    assert next_move.classify(cp(100), cp(0), {**C, "min_winrate_drop": 0.03}, 600)[0] == "blunder"


L = lambda m, s: Line(s, [m], 10)


@pytest.mark.parametrize("lines,played,score,ok", [
    ([L("a", cp(300)), L("b", cp(-100))], "c", cp(-500), True),
    ([L("a", cp(300)), L("b", cp(250))], "c", cp(-500), False),        # 次善手との差が小さい
    ([L("a", cp(300)), L("b", cp(-100))], "a", cp(300), False),        # 実戦の手が最善
    ([L("a", cp(300))], "c", cp(-500), False),                         # 候補が1つ
    ([L("a", mate(5, True)), L("b", cp(0))], "c", cp(0), False),       # 詰みは詰将棋へ
    ([L("a", cp(-1500)), L("b", cp(-3000))], "c", cp(-9000), False),   # 最善でも負けに近い
    ([L("a", cp(2500)), L("b", cp(0))], "c", cp(0), False)])           # 大差
def test_judge(lines, played, score, ok):
    assert next_move.judge(lines, played, score, C, 600)[0] is ok


def test_settled_depth():
    assert next_move.settled_depth([(1, "a"), (2, "b"), (3, "a"), (4, "a")]) == 3
