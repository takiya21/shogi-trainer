"""評価値。USIの値は常に「手番側から見た値」なので、for_side で視点をそろえる。"""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Score:
    kind: str       # "cp" | "mate"
    value: int      # cp: 評価値 / mate: 詰みまでの手数(0は手数不明)
    winning: bool = True  # mateのときだけ意味を持つ。視点側が勝ちか

    @staticmethod
    def from_usi(kind, text):
        if kind == "cp":
            return Score("cp", int(text))
        if kind == "mate":  # "5" "-4" "+" "-" "-0"
            n = text.lstrip("+-")
            return Score("mate", int(n) if n else 0, not text.startswith("-"))
        raise ValueError(f"未知の評価値: {kind} {text}")

    @staticmethod
    def from_json(e):
        return Score("cp", e["value"]) if e["kind"] == "cp" else Score("mate", e["ply"], e["winning"])

    def flipped(self):
        if self.kind == "cp":
            return Score("cp", -self.value)
        return Score("mate", self.value, not self.winning)

    def for_side(self, turn, side):
        """手番 turn から見た値を、side から見た値に直す。"""
        return self if turn == side else self.flipped()

    def winrate(self, scale):
        if self.kind == "mate":
            return 1.0 if self.winning else 0.0
        return 1 / (1 + math.exp(-max(-20000, min(20000, self.value)) / scale))

    def to_json(self):
        if self.kind == "cp":
            return {"kind": "cp", "value": self.value}
        return {"kind": "mate", "ply": self.value, "winning": self.winning}
