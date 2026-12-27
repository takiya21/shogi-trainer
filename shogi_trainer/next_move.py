"""自分の悪手から「次の一手」の候補を選び、出題できるかを判定する。"""


def classify(before, after, cfg, scale):
    """自分の1手を分類する。before/after は自分から見た評価値。

    戻り値: (区分, 勝率の低下)
    """
    drop = before.winrate(scale) - after.winrate(scale)
    if before.kind == "mate":
        if before.winning and not (after.kind == "mate" and after.winning):
            return "missed_mate", drop          # 詰みを逃した → 詰将棋側で扱う
        return "mate", drop
    if abs(before.value) >= cfg["decided_cp"]:
        return "decided", drop                  # 既に大差
    if drop < cfg["min_winrate_drop"]:
        return "ok", drop
    if after.kind == "mate" and not after.winning:
        return "blunder_into_mate", drop        # 自玉が詰む手を指した
    return "blunder", drop


CANDIDATES = ("blunder", "blunder_into_mate")


def judge(lines, played, played_score, cfg, scale):
    """詳しく調べ直した結果で出題可否を決める。値はすべて自分から見たもの。

    戻り値: (採用するか, 理由, 勝率差の情報)
    """
    if len(lines) < 2:
        return False, "合法手が1つしかない", {}
    best, second = lines[0], lines[1]
    wb, ws, wp = best.score.winrate(scale), second.score.winrate(scale), played_score.winrate(scale)
    info = {"gap": round(wb - ws, 4), "drop": round(wb - wp, 4)}
    if best.pv[0] == played:
        return False, "調べ直すと実戦の手が最善", info
    if best.score.kind == "mate":
        return False, "詰みがある局面(詰将棋で扱う)" if best.score.winning else "既に負けの局面", info
    if abs(best.score.value) >= cfg["decided_cp"]:
        return False, "既に大差の局面", info
    if wb < cfg["min_best_winrate"]:
        return False, "最善でも負けに近い", info
    if wb - wp < cfg["min_winrate_drop"]:
        return False, "調べ直すと勝率の低下が基準未満", info
    if wb - ws < cfg["min_gap"]:
        return False, "次善手との差が小さい", info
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
