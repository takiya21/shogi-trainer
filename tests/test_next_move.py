import pytest

from shogi_trainer import config, next_move
from shogi_trainer.score import Score
from shogi_trainer.usi import Line

C = config.load(config.ROOT / "config.toml")["next_move"]
cp = lambda v: Score("cp", v)
mate = lambda n, w: Score("mate", n, w)


@pytest.mark.parametrize("before,after,want", [
    (cp(100), cp(80), "ok"), (cp(200), cp(-600), "blunder"), (cp(100), cp(900), "ok"),
    (cp(3000), cp(500), "blunder"), (cp(-2500), cp(-4000), "ok"),              # 大差でも、勝率が大きく下がれば対象
    (cp(0), mate(5, False), "blunder_into_mate"),
    (mate(5, True), cp(3000), "missed_mate"), (mate(5, True), cp(-300), "missed_mate"),
    (mate(5, True), mate(3, True), "ok"), (mate(4, False), mate(2, False), "ok")])
def test_classify(before, after, want):
    assert next_move.classify(before, after, C, 600)[0] == want


def test_threshold_is_configurable():
    assert next_move.classify(cp(100), cp(0), {**C, "min_winrate_drop": 0.03}, 600)[0] == "blunder"


L = lambda m, s: Line(s, [m], 10)


@pytest.mark.parametrize("lines,score,ok", [
    ([L("a", cp(300)), L("b", cp(-100))], cp(-500), True),
    ([L("a", cp(300)), L("b", cp(250))], cp(-500), True),          # 次善手との差が小さい
    ([L("a", cp(300)), L("b", cp(-100))], cp(250), True),          # 調べ直すと低下が小さい
    ([L("a", mate(5, True)), L("b", cp(0))], cp(0), True),         # 詰みがある
    ([L("a", cp(2500)), L("b", cp(0))], cp(0), True),              # 大差
    ([L("a", cp(300))], cp(-500), False),                          # 候補が1つ
    ([L("a", cp(-1500)), L("b", cp(-3000))], cp(-9000), False)])   # 最善でも負けに近い
def test_judge(lines, score, ok):
    assert next_move.judge(lines, score, C, 600)[0] is ok


def test_settled_depth():
    assert next_move.settled_depth([(1, "a"), (2, "b"), (3, "a"), (4, "a")]) == 3
