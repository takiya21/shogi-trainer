"""自分の悪手から「次の一手」の候補を選び、出題できるかを判定する。"""


def classify(before, after, cfg, scale):
    """自分の1手を分類する。before/after は自分から見た評価値。大差の局面や終盤も区別せずに扱う。

    戻り値: (区分, 勝率の低下)
    """
    drop = before.winrate(scale) - after.winrate(scale)
    if before.kind == "mate" and before.winning and not (after.kind == "mate" and after.winning):
        return "missed_mate", drop          # 詰みを逃した。まだ勝勢で勝率がほとんど下がらなくても対象
    if drop < cfg["min_winrate_drop"]:
        return "ok", drop
    if after.kind == "mate" and not after.winning:
        return "blunder_into_mate", drop    # 自玉が詰む手を指した
    return "blunder", drop


CANDIDATES = ("missed_mate", "blunder", "blunder_into_mate")
LOST = "最善でも負けに近い"


def judge(lines, played_score, cfg, scale):
    """詳しく調べ直した結果で出題可否を決める。値はすべて自分から見たもの。

    上位の候補はどれも正解にするので、次善手との差は問わない。
    戻り値: (採用するか, 理由, 勝率差の情報)
    """
    if len(lines) < 2:
        return False, "合法手が1つしかない", {}
    wb, ws, wp = (s.winrate(scale) for s in (lines[0].score, lines[1].score, played_score))
    info = {"gap": round(wb - ws, 4), "drop": round(wb - wp, 4)}
    if wb < cfg["min_best_winrate"]:
        return False, LOST, info
    return True, "", info


def settled_depth(history):
    """最善手が最終的な手に定まった深さ。深いほど見つけにくい手の目安になる。"""
    if not history:
        return None
    final, depth = history[-1][1], history[-1][0]
    for d, m in reversed(history):
        if m != final:
            break
        depth = d
    return depth
