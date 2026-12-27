"""サイト(JavaScript)の合法手を、cshogi と照合する。"""
import json
import random
import shutil
import subprocess

import cshogi
import pytest

from shogi_trainer.config import ROOT

JS = """
import {{ readFileSync }} from "node:fs";
import {{ legalMoves, parseSfen, isCheckmate }} from "{url}";
const out = JSON.parse(readFileSync(0)).map((s) => {{ const p = parseSfen(s); return [legalMoves(p).sort(), isCheckmate(p)]; }});
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="nodeがない")
def test_legal_moves_match_cshogi():
    rnd, sfens = random.Random(1), ["7nk/7p1/6G1G/9/9/9/9/9/4K4 b P 1", "7nk/7p1/6G1G/9/9/9/9/9/4K4 b L 1"]
    while len(sfens) < 1200:
        b = cshogi.Board()
        for _ in range(250):
            ms = list(b.legal_moves)
            if not ms:
                sfens.append(b.sfen())
                break
            b.push(rnd.choice(ms))
            if rnd.random() < .08 or b.is_check() and rnd.random() < .5:
                sfens.append(b.sfen())
    js = JS.format(url=(ROOT / "site" / "shogi.js").as_uri())
    r = subprocess.run(["node", "--input-type=module", "-e", js], input=json.dumps(sfens), text=True,
                       capture_output=True, check=True)
    for sfen, (moves, mate) in zip(sfens, json.loads(r.stdout), strict=True):
        b = cshogi.Board(sfen)
        want = sorted(cshogi.move_to_usi(m) for m in b.legal_moves)
        assert moves == want, (sfen, set(moves) ^ set(want))
        assert mate == (b.is_check() and not want)
