from shogi_trainer import site_data

BASE = {"ply": 1, "sfen": "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1", "turn": "gote"}
MATE = {**BASE, "id": "m", "type": "mate", "class": "real_mate", "mate_ply": 1, "reasons": [], "attacker_is_me": True,
        "answer": ["G*8g"], "answer_ja": ["△８七金"], "other_solutions": [], "minor_duals": [], "pieces_left": 1}
NEXT = {**BASE, "id": "n", "type": "next_move", "answer": "5d5e",
        "candidates": [{"move": "5d5e", "score": {}, "winrate": .8, "pv": ["5d5e"], "pv_ja": ["△５五歩"]}],
        "played": {"move": "4b5b", "move_ja": "△５二飛", "score": {}, "winrate": .7, "refutation": ["x"], "refutation_ja": ["y"]}}


EVALS = [{"kind": "cp", "value": 50, "winrate": .52, "pv": []},
         {"kind": "mate", "ply": 0, "winning": True, "winrate": 1.0, "pv": []}]
META = {"engine": "E", "model": "M", "settings": {"analysis": {"scan_ms": 2000, "verify_ms": 30000, "multipv": 3}}}


def result(problems, evals=EVALS):
    return {**META, "game": {"moves": ["7g7f"], "evals": evals, "my_side": "gote"}, "problems": problems}


def test_build_merges_and_drops_undetermined():
    a = result([MATE, NEXT, {**MATE, "id": "u", "class": "undetermined"}])
    d = site_data.build([a, a])
    assert [p["id"] for p in d["problems"]] == ["m", "n"]
    n = d["problems"][1]
    assert n["played"]["pv"] == ["4b5b", "x"]
    assert n["info"]["model"] == "M" and n["info"]["ms"] == 30000
    assert n["candidates"][0]["depth"] is None          # 深さを記録する前の結果も読める
    assert "evals" not in str(d) and "my_side" not in str(d)


def test_next_move_carries_only_a_few_moves_of_the_real_game():
    r = result([{**NEXT, "ply": 2, "sfen": "lnsgkgsnl/1r5b1/ppppppppp/9/9/2P6/PP1PPPPPP/1B5R1/LNSGKGSNL w - 2"}])
    r["game"]["moves"] = ["7g7f"] + ["8b7b", "2h3h", "7b8b", "3h2h"] * 5
    g = site_data.build([r])["problems"][0]["game"]
    assert g["moves"][:2] == ["8b7b", "2h3h"]            # 出題局面で実際に指した手から始まる
    assert len(g["moves"]) == len(g["ja"]) == site_data.PV_MAX


def test_mate_values_are_seen_from_the_solver():
    mine, theirs = MATE, {**MATE, "id": "o", "attacker_is_me": False}
    a, b = site_data.build([result([mine, theirs])])["problems"]
    assert a["before"]["score"]["value"] == 50 and a["played"]["score"]["winning"] is True
    assert b["before"]["score"]["value"] == -50 and b["before"]["winrate"] == .48
    assert b["played"]["score"]["winning"] is False and b["played"]["winrate"] == 0


def test_mate_left_on_the_final_position():
    p = {**MATE, "ply": 2}
    assert site_data.build([result([p])])["problems"][0]["played"] is None
