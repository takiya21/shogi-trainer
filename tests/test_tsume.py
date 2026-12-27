import pytest

from shogi_trainer.tsume import Solver

# 玉方の持駒は、全ての駒が盤上か持駒にある約束に合わせて多めに持たせる
CASES = {
    # 5一玉・5三歩に金1枚: 5二金まで
    "one_ply": ("4k4/9/4P4/9/9/9/9/9/4K4 b G2r2b3g4s4n4l17p 1", "tsume", 1),
    # 金2枚: 1手詰で1枚余る
    "surplus": ("4k4/9/4P4/9/9/9/9/9/4K4 b 2G2r2b2g4s4n4l17p 1", "real_mate", 1),
    "no_mate": ("4k4/9/9/9/9/9/9/9/4K4 b G2r2b3g4s4n4l18p 1", None, None),
}


@pytest.mark.parametrize("name", ["one_ply", "surplus", "no_mate"])
def test_class(name):
    sfen, kind, ply = CASES[name]
    r = Solver().solve(sfen)
    assert (r and r["class"], r and r["ply"]) == (kind, ply), r


def test_futile_interposition_counts_as_mate():
    # 1一玉に2二飛(2三歩の支え)と1九飛。どこに合駒しても同飛で詰み
    from cshogi import Board
    b = Board("8k/7R1/7P1/9/9/9/9/9/4K3R w 2b4g4s4n4l17p 1")
    assert b.is_check() and list(b.legal_moves)
    assert Solver().checkmated(b)


def test_time_limit_is_reported_not_guessed():
    r = Solver(max_ply=11, time_limit_s=0).solve(CASES["one_ply"][0])
    assert r["class"] == "undetermined"


def test_unsupported_interposition_is_not_futile():
    # 支えのない1二の合駒は、取った飛を玉で取り返せる
    from cshogi import Board
    b = Board("8k/9/9/9/9/9/7R1/9/4K3R w 2b4g4s4n4l18p 1")
    assert not Solver().checkmated(b)


def brute(b, n):
    """df-pnも無駄合も使わない素朴な全探索での最短手数(比較用)。"""
    import cshogi
    for limit in range(1, n + 1, 2):
        if brute_att(b, limit):
            return limit


def brute_att(b, n):
    for m in list(b.legal_moves):
        b.push(m)
        ok = b.is_check() and brute_def(b, n - 1)
        b.pop()
        if ok:
            return True
    return False


def brute_def(b, n):
    ms = list(b.legal_moves)
    if not ms:
        return True
    if n < 2:
        return False
    for m in ms:
        b.push(m)
        ok = brute_att(b, n - 1)
        b.pop()
        if not ok:
            return False
    return True


def random_positions(count, seed):
    """玉の近くに攻方の駒を置いた無作為な局面。残りの駒は玉方の持駒にする。"""
    import random

    import cshogi
    rnd, out = random.Random(seed), []
    while len(out) < count:
        left = dict(R=2, B=2, G=4, S=4, N=4, L=4, P=18)
        grid = [[""] * 9 for _ in range(9)]
        kx = rnd.randrange(5, 9)
        grid[0][kx] = "k"
        for _ in range(rnd.randint(3, 5)):
            x, y, c = rnd.randrange(4, 9), rnd.randrange(0, 4), rnd.choice("RBGSNP")
            if not grid[y][x] and not (c in "NP" and y < 2):
                black = rnd.random() < 0.6
                grid[y][x] = c if black else c.lower()
                left[c] -= 1
        hand = ""
        for c in rnd.sample("GSNRB", 2):
            if left[c] > 0:
                hand, left[c] = hand + c, left[c] - 1
        rows = []
        for row in grid:
            r, e = "", 0
            for c in row:
                if c:
                    r, e = r + (str(e) if e else "") + c, 0
                else:
                    e += 1
            rows.append(r + (str(e) if e else ""))
        hand += "".join((str(n) if n > 1 else "") + c.lower() for c, n in left.items() if n > 0)
        b = cshogi.Board("/".join(rows) + f" b {hand} 1")
        nifu = any(sum(grid[y][x] == p for y in range(9)) > 1 for x in range(9) for p in "Pp")
        exposed = cshogi.Board(b.sfen().replace(" b ", " w ")).is_check()   # 攻方の手番で玉が取れる局面は除く
        if not nifu and not exposed:
            out.append(b.sfen())
    return out


@pytest.mark.parametrize("seed", range(4))
def test_against_brute_force(seed):
    """無作為な局面で、短手数の詰みの有無と手数を全探索と比べる。"""
    from cshogi import Board, DfPn
    mates = 0
    for sfen in random_positions(60, seed):
        want = brute(Board(sfen), 3)
        s = Solver(max_ply=3, dfpn_nodes=300)   # 不明な手は候補に残るので、少なくても結果は変わらない
        got = s.att_len(Board(sfen), 3)
        if want is not None:
            mates += 1
            assert got is not None and got <= want, sfen      # 無駄合を数えない分だけ短くなり得る
        if got is not None and (want is None or got < want):  # 無駄合を除いた分の差。本当に詰むことは確かめる
            assert set("RBL") & set(sfen), sfen
            assert DfPn(200, 100000, 32767).search(Board(sfen)), sfen
    assert mates >= 3


@pytest.mark.parametrize("sfen,first", [
    ("4r1B1k/9/4r2b1/9/9/9/9/9/9 b SN4g3s3n4l18p 1", "S*2b"),
    ("7k1/4s4/9/7N1/9/9/9/9/9 b GN2r2b3g3s2n4l18p 1", "G*3b"),
])
def test_three_ply_tsume(sfen, first):
    r = Solver().solve(sfen)
    assert (r["class"], r["ply"], r["line"][0], r["pieces_left"]) == ("tsume", 3, first, 0)


@pytest.mark.parametrize("sfen,firsts", [      # 全探索で求めた、3手以内に詰む初手
    ("4G3k/4S4/7G1/9/9/9/9/9/9 b BN2rb2g3s3n4l18p 1", {"B*2b", "B*3c"}),
    ("4S1k2/9/9/6N2/9/9/9/9/9 b GN2r2b3g3s2n4l18p 1", {"5a4b+", "G*2b"}),
    ("7rk/8B/6R1B/6N2/9/9/9/9/9 b GS3g3s3n4l18p 1", {"1b2a+", "G*2b", "S*2b"}),
])
def test_other_first_move_is_yozume(sfen, firsts):
    from cshogi import Board, move_to_usi
    b, brute_firsts = Board(sfen), set()
    for m in list(b.legal_moves):
        b.push(m)
        if b.is_check() and brute_def(b, 2):
            brute_firsts.add(move_to_usi(m))
        b.pop()
    assert brute_firsts == firsts
    r = Solver().solve(sfen)
    assert r["class"] == "real_mate" and "余詰" in r["reasons"]
    assert firsts <= {r["line"][0]} | {d["move"] for d in r["other_solutions"] + r["minor_duals"] if d["ply"] == 1}
