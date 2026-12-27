"""解析結果(out/game-*.json)から、サイトが読む site/problems.json を作る。

公開される前提なので、問題に必要な項目だけを写す(棋譜は出題局面から数手だけ。全体・日付・ファイル名は入れない)。
使い方: python -m shogi_trainer.site_data
"""
import json

from .config import ROOT
from .pipeline import ja
from .score import Score

PV_MAX = 11      # 長い読み筋の後ろの方は当てにならないので、解説には載せない
COMMON = ("id", "type", "ply", "sfen", "turn")
MATE = ("class", "mate_ply", "reasons", "attacker_is_me", "answer", "answer_ja",
        "other_solutions", "minor_duals", "pieces_left")


def mate_context(p, r):
    """詰みの問題で、出題局面と実戦の手の後の評価値。解く側(詰ます側)から見た値にそろえる。"""
    g, i = r["game"], p["ply"] - 1

    def view(e):
        s = Score(e["kind"], e["value"]) if e["kind"] == "cp" else Score("mate", e["ply"], e["winning"])
        s = s if p["attacker_is_me"] else s.flipped()
        w = e["winrate"] if p["attacker_is_me"] else round(1 - e["winrate"], 4)
        return {"score": s.to_json(), "winrate": w, "depth": e.get("depth")}

    before = view(g["evals"][i])
    if i >= len(g["moves"]):         # 投了や時間切れで、この局面のまま終わった
        return before, None
    move, after = g["moves"][i], g["evals"][i + 1]
    pv = [move, *after["pv"]][:PV_MAX]
    return before, {"move": move, **view(after), "pv": pv, "pv_ja": ja(p["sfen"], pv)}


def convert(p, r):
    """1問をサイト用に直す。出題しないものは None。"""
    out = {k: p[k] for k in COMMON}
    an = r["settings"]["analysis"]
    info = {"engine": r["engine"], "model": r.get("model")}
    if p["type"] == "next_move":
        out["answer"] = p["answer"]
        out["candidates"] = [{**{k: c[k] for k in ("move", "score", "winrate")}, "depth": c.get("depth"),
                              "pv": c["pv"][:PV_MAX], "pv_ja": c["pv_ja"][:PV_MAX]} for c in p["candidates"]]
        pl = p["played"]
        out["played"] = {"move": pl["move"], "score": pl["score"], "winrate": pl["winrate"], "depth": pl.get("depth"),
                         "pv": [pl["move"], *pl["refutation"]][:PV_MAX], "pv_ja": [pl["move_ja"], *pl["refutation_ja"]][:PV_MAX]}
        game = r["game"]["moves"][p["ply"] - 1:][:PV_MAX]     # 実際の対局の続き
        out["game"] = {"moves": game, "ja": ja(p["sfen"], game)}
        out["info"] = {**info, "ms": an["verify_ms"], "played_ms": pl.get("ms"), "multipv": an["multipv"],
                       "nodes": p["candidates"][0].get("nodes"), "settled_depth": p.get("settled_depth")}
        return out
    if p["class"] == "undetermined":     # 正解を断定できない
        return None
    before, played = mate_context(p, r)
    return {**out, **{k: p[k] for k in MATE}, "before": before, "played": played,
            "info": {**info, "ms": an["scan_ms"], "nodes": r["game"]["evals"][p["ply"] - 1].get("nodes")}}


def build(results):
    problems = {}
    for r in results:
        for p in r["problems"]:
            c = convert(p, r)
            if c:
                problems.setdefault(c["id"], c)
    return {"version": 1, "problems": list(problems.values())}


def main():
    files = sorted((ROOT / "out").glob("game-*.json"))
    data = build(json.loads(f.read_text("utf-8")) for f in files)
    path = ROOT / "site" / "problems.json"
    tmp = path.with_suffix(".tmp")       # 書きかけをサイトに読ませない
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)
    print(f"{len(files)}局 → {len(data['problems'])}問を site/problems.json に書き出しました")


if __name__ == "__main__":
    main()
