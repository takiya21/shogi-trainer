"""KIF / KI2 / CSA の読み込み。対局者名は自分の側の判定だけに使い、外へ出さない。"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import cshogi
from cshogi import CSA, KI2, KIF, Board


@dataclass
class Game:
    start_sfen: str
    moves: list          # USI形式
    my_side: int         # cshogi.BLACK(先手・下手) / WHITE
    winner: int | None
    names: tuple = field(repr=False, default=())


def _decode(raw):
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise ValueError("文字コードを判別できません(UTF-8かShift_JISにしてください)")


def parse(text, ext):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if ext == ".csa":
        p = CSA.Parser.parse_str(text)[0]
    elif ext in (".kif", ".kifu", ".ki2", ".ki2u"):
        text = re.split(r"^変化：", text, maxsplit=1, flags=re.M)[0]   # 本譜だけを読む
        if ext.startswith(".kif"):
            text = re.sub(r"^(\s*\d+\s+)同(?:[ 　]*)(?=[^ 　])", r"\1同　", text, flags=re.M)
            p = KIF.Parser.parse_str(text)
        else:
            # cshogi 1.3.4 は1行に3手以上あると読めないので、1手ずつ改行する
            text = re.sub(r"[ 　]*([▲△☗☖▼▽])(同[ 　]*)?", lambda m: "\n" + m[1] + ("同　" if m[2] else ""), text)
            p = KI2.Parser.parse_str(text)
    else:
        raise ValueError(f"未対応の形式: {ext}")

    board, moves = Board(p.sfen), []
    for i, m in enumerate(p.moves, 1):
        if not board.is_legal(m):
            raise ValueError(f"{i}手目を合法手として読めません")
        moves.append(cshogi.move_to_usi(m))
        board.push(m)
    if ext.startswith(".kif"):
        count = len(re.findall(r"^\s*\d+\s+(?:[１-９][一二三四五六七八九]|同　)", text, flags=re.M))
        if count != len(moves):
            raise ValueError(f"棋譜は{count}手ですが{len(moves)}手しか読めません")
    if not moves:
        raise ValueError("指し手がありません")
    winner = {cshogi.BLACK_WIN: cshogi.BLACK, cshogi.WHITE_WIN: cshogi.WHITE}.get(p.win)
    return p.sfen, moves, tuple(n or "" for n in p.names), winner


def side_of(names, my_names):
    hits = [i for i, n in enumerate(names) if n.strip() in {m.strip() for m in my_names if m.strip()}]
    if len(hits) != 1:
        raise ValueError("どちらが自分か判定できません。--side sente|gote で指定するか、"
                         "config.local.toml の player.names を確認してください")
    return hits[0]


def load(path, my_names=(), side=None):
    path = Path(path)
    sfen, moves, names, winner = parse(_decode(path.read_bytes()), path.suffix.lower())
    my = side if side is not None else side_of(names, my_names)
    return Game(sfen, moves, my, winner, names)


def boards(game):
    """各手を指す前の局面と、終局図を順に返す。"""
    b = Board(game.start_sfen)
    yield b.copy()
    for m in game.moves:
        b.push_usi(m)
        yield b.copy()
