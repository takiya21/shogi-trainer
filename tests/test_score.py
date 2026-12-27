import cshogi
import pytest

from shogi_trainer.score import Score
from shogi_trainer.usi import Engine, parse_info

S, G = cshogi.BLACK, cshogi.WHITE


@pytest.mark.parametrize("turn,side,want", [(S, S, 300), (G, S, -300), (S, G, -300), (G, G, 300)])
def test_cp_is_seen_from_my_side(turn, side, want):
    assert Score.from_usi("cp", "300").for_side(turn, side).value == want


@pytest.mark.parametrize("text,ply,win", [("5", 5, True), ("-4", 4, False), ("+", 0, True), ("-", 0, False), ("-0", 0, False)])
def test_mate(text, ply, win):
    s = Score.from_usi("mate", text)
    assert (s.value, s.winning) == (ply, win)
    f = s.for_side(G, S)
    assert (f.value, f.winning) == (ply, not win)
    assert s.winrate(600) == (1.0 if win else 0.0)


def test_winrate_symmetry():
    s = Score("cp", 500)
    assert s.winrate(600) + s.flipped().winrate(600) == pytest.approx(1)
    assert Score("cp", 0).winrate(600) == 0.5


def test_parse_info():
    n, l = parse_info("info depth 12 seldepth 20 multipv 2 score cp -45 nodes 9 pv 7g7f 3c3d")
    assert (n, l.score.value, l.pv, l.depth, l.exact) == (2, -45, ["7g7f", "3c3d"], 12, True)
    assert not parse_info("info depth 3 score cp 10 upperbound pv 7g7f")[1].exact
    assert parse_info("info string hello") is None


def test_collect_prefers_exact_and_keeps_order():
    r = Engine.collect(["info depth 5 multipv 1 score cp 80 pv 7g7f", "info depth 5 multipv 2 score cp 20 pv 2g2f",
                        "info depth 6 multipv 1 score cp 999 lowerbound pv 7g7f", "bestmove 7g7f"])
    assert [(l.pv[0], l.score.value) for l in r.lines] == [("7g7f", 80), ("2g2f", 20)]
