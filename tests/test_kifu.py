import cshogi
import pytest

from shogi_trainer import kifu

KIF = """手合割：平手
先手：先手太郎
後手：後手花子
手数----指手---------消費時間--
   1 ７六歩(77)   ( 0:01/00:00:01)
   2 ３四歩(33)   ( 0:01/00:00:01)
   3 ２二角成(88) ( 0:01/00:00:02)
   4 同　銀(31)   ( 0:01/00:00:02)
   5 投了         ( 0:01/00:00:03)
まで4手で後手の勝ち

変化：3手
   3 ２六歩(27)   ( 0:01/00:00:02)
"""
MOVES = ["7g7f", "3c3d", "8h2b+", "3a2b"]
CSA = "V2.2\nN+a\nN-b\nPI\n+\n+7776FU\n-3334FU\n+8822UM\n-3122GI\n%TORYO\n"


@pytest.mark.parametrize("enc", ["cp932", "utf-8", "utf-8-sig"])
def test_kif_encodings_and_variation(tmp_path, enc):
    f = tmp_path / "a.kif"
    f.write_bytes(KIF.replace("\n", "\r\n").encode(enc))
    g = kifu.load(f, ["後手花子"])
    assert g.moves == MOVES and g.my_side == cshogi.WHITE and g.winner == cshogi.WHITE
    assert "花子" not in repr(g)


def test_csa():
    assert kifu.parse(CSA, ".csa")[1] == MOVES


def test_ki2():
    text = "先手：a\n後手：b\n\n▲７六歩 △３四歩 ▲２二角成 △同銀\nまで4手で後手の勝ち\n"
    assert kifu.parse(text, ".ki2")[1] == MOVES


def test_same_square_with_plain_space():
    assert kifu.parse(KIF.replace("同　銀", "同 銀"), ".kif")[1] == MOVES


def test_illegal_move_is_an_error():
    with pytest.raises(ValueError, match="1手目"):
        kifu.parse(KIF.replace("７六歩(77)", "７五歩(77)"), ".kif")


def test_handicap_starts_with_gote():
    text = "手合割：角落ち\n下手：a\n上手：b\n   1 ３四歩(33)\n   2 ７六歩(77)\n"
    sfen, moves, *_ = kifu.parse(text, ".kif")
    assert sfen.split()[1] == "w" and moves == ["3c3d", "7g7f"]


@pytest.mark.parametrize("names", [[], ["誰か"], ["先手太郎", "後手花子"]])
def test_side_must_be_unique(names):
    with pytest.raises(ValueError):
        kifu.side_of(("先手太郎", "後手花子"), names)


@pytest.mark.parametrize("end", ["持将棋", "千日手"])
def test_draw_has_no_winner(end):
    text = f"手合割：平手\n先手：自分\n後手：相手\n   1 ７六歩(77)\n   2 ３四歩(33)\n   3 {end}\n"
    _, moves, _, winner = kifu.parse(text, ".kif")
    assert moves == ["7g7f", "3c3d"] and winner is None
