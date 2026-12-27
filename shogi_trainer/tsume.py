"""詰みの確認と、詰将棋としての条件の判定。

実戦の局面では盤上・持駒を合わせて全ての駒があるので、玉方の持駒は
「攻方の駒と盤上の駒を除いた残り全部」という詰将棋の約束と自然に一致する。

分類:
  tsume        余詰なし・駒余りなし
  real_mate    詰みはあるが、余詰か駒余りがある(実戦の詰み)
  undetermined 手数・探索量の上限、または合駒の扱いのため判定できない
"""
import time

import cshogi
from cshogi import Board, DfPn

usi = cshogi.move_to_usi


class Limit(Exception):
    pass


class Solver:
    def __init__(self, max_ply=11, dfpn_nodes=100000, time_limit_s=20):
        self.max_ply = max_ply
        self.dfpn = DfPn(200, dfpn_nodes, 32767)
        self.time_limit = time_limit_s
        self.reset()

    def reset(self):
        self.deadline = time.monotonic() + self.time_limit
        self.att, self.dfn, self.proof, self.mated = {}, {}, {}, {}

    def _tick(self):
        if time.monotonic() > self.deadline:
            raise Limit("時間の上限")

    @staticmethod
    def key(b):
        return b.sfen().rsplit(" ", 1)[0]

    # --- df-pn: 手数を問わない詰みの有無 ---
    def mates_after(self, b):
        """王手をかけた後(玉方の手番)の局面が詰むか。True/False/None(不明)"""
        k = self.key(b)
        if k not in self.proof:
            self._tick()
            if not list(b.legal_moves):
                self.proof[k] = True
            else:
                self.dfpn.search_andnode(b)
                self.proof[k] = {DfPn.MATE: True, DfPn.NO_MATE: False}.get(self.dfpn.result)
        return self.proof[k]

    def mating_moves(self, b, certain=True):
        """詰みに至る王手のリスト。不明な手は、certain なら Limit、そうでなければ候補に残す。"""
        out = []
        for m in b.check_moves:
            b.push(m)
            try:
                r = self.mates_after(b)
            finally:
                b.pop()
            if r is None and certain:
                raise Limit("詰み探索の上限")
            if r is not False:
                out.append(m)
        return out

    # --- 無駄合 ---
    def futile(self, b, m):
        """合駒 m を同じ地点で取って、なお詰み上がりなら無駄合とする。b は m を指す前。"""
        if not cshogi.move_is_drop(m):
            return False
        sq = cshogi.move_to(m)
        b.push(m)
        try:
            for r in b.check_moves:
                if cshogi.move_to(r) == sq and not cshogi.move_is_drop(r):
                    b.push(r)
                    try:
                        ok = self.checkmated(b)
                    finally:
                        b.pop()
                    if ok:
                        return True
            return False
        finally:
            b.pop()

    def checkmated(self, b):
        """詰み上がりか(無駄合しかできない場合も含む)。"""
        if not b.is_check():
            return False
        # 詰み上がりかどうかは、盤面と「玉方が何を打てるか」だけで決まる
        k = (b.sfen().split(" ")[0], b.turn, tuple(n > 0 for n in b.pieces_in_hand[b.turn]))
        if k not in self.mated:
            self._tick()
            moves = sorted(b.legal_moves, key=cshogi.move_is_drop)
            self.mated[k] = all(self.futile(b, m) for m in moves)
        return self.mated[k]

    # --- 最短手数(玉方は最長に逃げる) ---
    def att_len(self, b, limit):
        """limit手以内の最短詰み手数。なければ None。"""
        k = self.key(b)
        exact, searched = self.att.get(k, (None, 0))
        if exact is not None:
            return exact if exact <= limit else None
        if searched >= limit:
            return None
        self._tick()
        moves = self.mating_moves(b, certain=False)
        for n in range(searched + 1 if searched % 2 == 0 else searched + 2, limit + 1, 2):
            for m in moves:
                b.push(m)
                try:
                    d = self.def_len(b, n - 1)
                finally:
                    b.pop()
                if d is not None:
                    self.att[k] = (d + 1, n)
                    return d + 1
            self.att[k] = (None, n)
        return None

    def def_len(self, b, limit):
        """玉方の手番から詰むまでの最長手数。limitを超えるなら None。"""
        k = self.key(b)
        exact, failed = self.dfn.get(k, (None, -1))
        if exact is not None:
            return exact if exact <= limit else None
        if failed >= limit:
            return None
        if self.checkmated(b):
            self.dfn[k] = (0, 0)
            return 0
        worst = 0
        if limit < 2:
            worst = None
        else:
            for m in list(b.legal_moves):
                if self.futile(b, m):
                    continue
                b.push(m)
                try:
                    a = self.att_len(b, limit - 1)
                finally:
                    b.pop()
                if a is None:
                    worst = None
                    break
                worst = max(worst, a + 1)
        self.dfn[k] = (worst, limit) if worst is not None else (None, limit)
        return worst

    # --- 作意手順 ---
    def lines(self, b, n, cap=64):
        """攻方最短・玉方最長の手順を列挙する(攻方は最短手を1つ選ぶ)。"""
        self._tick()
        for m in self.mating_moves(b, certain=False):
            b.push(m)
            try:
                if self.def_len(b, n - 1) != n - 1:
                    continue
                if n == 1:
                    return [([m], self._hand_left(b))]
                out = []
                for r in list(b.legal_moves):
                    if self.futile(b, r):
                        continue
                    b.push(r)
                    try:
                        if self.att_len(b, n - 2) == n - 2:
                            out += [([m, r] + s, left) for s, left in self.lines(b, n - 2, cap)]
                    finally:
                        b.pop()
                    if len(out) > cap:
                        raise Limit("同手数の変化が多すぎる")
                return out
            finally:
                b.pop()
        return []

    @staticmethod
    def _hand_left(b):
        """詰め上がり(玉方の手番)での攻方の持駒の枚数。"""
        return sum(b.pieces_in_hand[1 - b.turn])

    def solve(self, sfen):
        """詰みがなければ None。あれば分類と手順を返す。"""
        self.reset()
        b = Board(sfen)
        try:
            if not self.mating_moves(b):
                return None
        except Limit as e:
            self.dfpn.search(b)
            if self.dfpn.result != DfPn.MATE:
                return None
            return self._result("undetermined", [str(e)], pv=self.dfpn.get_pv(b))
        self.dfpn.search(b)
        pv = list(self.dfpn.get_pv(b)) if self.dfpn.result == DfPn.MATE else []
        try:
            n = self.att_len(b, self.max_ply)
            if n is None:
                return self._result("undetermined", [f"{self.max_ply}手以内では詰まない"], pv=pv)
            cands = self.lines(b, n)
            # 同手数なら駒の余らない手順を作意とし、合駒を打たない手順を優先する
            main, left = min(cands, key=lambda c: (c[1] > 0, sum(cshogi.move_is_drop(m) for m in c[0][1::2])))
            return self._judge(b, main, left)
        except Limit as e:
            return self._result("undetermined", [str(e)], pv=pv)

    def _judge(self, b, main, left):
        reasons, duals, variants, drops = [], [], [], False
        for i, m in enumerate(main):
            if i % 2 == 0:
                for a in self.mating_moves(b):
                    if a == m:
                        continue
                    rec = {"ply": i + 1, "move": usi(a)}
                    if usi(a).rstrip("+") == usi(m).rstrip("+"):
                        variants.append({**rec, "type": "promotion"})   # 成・不成の非限定
                    elif i == len(main) - 1:
                        variants.append({**rec, "type": "final"})       # 最終手余詰
                    else:
                        duals.append(rec)
            elif cshogi.move_is_drop(m):
                drops = True
            b.push(m)
        for _ in main:
            b.pop()
        if duals:
            reasons.append("余詰")
        if left:
            reasons.append("駒余り")
        kind = "real_mate" if reasons else "tsume"
        if drops and not duals:   # 複雑な無駄合は見分けられないので断定しない
            kind = "undetermined"
            reasons.append("合駒が無駄合かどうか判定できない")
        return self._result(kind, reasons, main, len(main), left, duals, variants)

    @staticmethod
    def _result(kind, reasons, line=(), ply=None, left=None, duals=(), variants=(), pv=()):
        return {"class": kind, "reasons": reasons, "ply": ply, "line": [usi(m) for m in (line or pv)],
                "line_is_shortest": bool(line), "pieces_left": left,
                "other_solutions": list(duals), "minor_duals": list(variants)}
