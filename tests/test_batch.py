from shogi_trainer import batch

KIF = "手合割：平手\n先手：自分\n後手：相手\n   1 {}\n   2 ３四歩(33)\n"


def test_pending_skips_done_duplicates_and_unreadable(tmp_path):
    src, out, log = tmp_path / "k", tmp_path / "o", []
    src.mkdir(), out.mkdir()
    for name, move in [("a", "７六歩(77)"), ("b", "２六歩(27)"), ("copy", "７六歩(77)"), ("bad", "７五歩(77)")]:
        (src / f"{name}.kif").write_text(KIF.format(move), "utf-8")
    (src / "memo.txt").write_text("x")
    todo = batch.pending(src, out, ["自分"], log.append)
    assert [f.name for f, _ in todo] == ["a.kif", "b.kif"]
    assert len(log) == 1 and "bad.kif" in log[0]
    batch.save(out / batch.out_name(todo[0][1]), {})
    assert [f.name for f, _ in batch.pending(src, out, ["自分"], log.append)] == ["b.kif"]
