"""棋譜1局 → 問題のdict。エンジンは analyze(start_sfen, moves, ms, multipv) を持つもの。"""
import hashlib
import time

import cshogi
from cshogi import KI2, Board

from . import kifu, next_move
from .score import Score
from .tsume import Solver

VERSION = 3      # 2: 読みの深さと局面数を記録 3: 大差・詰みの局面も出題し、次善手との差では外さない


def ja(sfen, moves):
    """USIの手順を日本語表記にする。"""
    b, out = Board(sfen), []
    for u in moves:
        m = b.move_from_usi(u)
        if not b.is_legal(m):
            break
        out.append(KI2.move_to_ki2(m, b))
        b.push(m)
    return out


def evaluate(game, b, i, engine, ms):
    line = engine.analyze(game.start_sfen, game.moves[:i], ms).lines[0]
    return {"score": line.score.for_side(b.turn, game.my_side), "pv": line.pv, "turn": b.turn,
            "depth": line.depth, "nodes": line.nodes}


def eval_json(e, scale):
    return {**e["score"].to_json(), "winrate": round(e["score"].winrate(scale), 4),
            "best": e["pv"][0] if e["pv"] else None, "pv": e["pv"], "depth": e.get("depth"), "nodes": e.get("nodes")}


def scan(game, engine, ms, log=lambda s: None):
    """全局面を調べ、自分から見た評価値の列を返す。"""
    out, boards = [], list(kifu.boards(game))
    for i, b in enumerate(boards):
        if not list(b.legal_moves):      # 詰み上がり: 手番側の負け
            out.append({"score": Score("mate", 0, b.turn != game.my_side), "pv": [], "turn": b.turn})
            continue
        out.append(evaluate(game, b, i, engine, ms))
        if i % 20 == 0:
            log(f"  {i}/{len(boards) - 1}手")
    return out


def problem_id(kind, sfen):
    return kind + "-" + hashlib.sha256(sfen.rsplit(" ", 1)[0].encode()).hexdigest()[:12]


def verify(game, bs, i, kind, engine, cfg, scale):
    """i+1手目を時間をかけて調べ直す。(True, 問題) か (False, 不採用の理由) を返す。"""
    nm, an, b, played = cfg["next_move"], cfg["analysis"], bs[i], game.moves[i]
    ms = an["verify_ms"]
    r = engine.analyze(game.start_sfen, game.moves[:i], ms, an["multipv"])
    hit = next((l for l in r.lines if l.pv[0] == played), None)
    if hit:
        ps, refute, pl = hit.score, hit.pv[1:], hit
    else:                       # 候補に入らない手は、指した後の局面を別に調べる
        ms //= 2
        pl = engine.analyze(game.start_sfen, game.moves[:i + 1], ms).lines[0]
        ps, refute = pl.score.for_side(1 - b.turn, b.turn), pl.pv
    ok, why, info = next_move.judge(r.lines, ps, nm, scale)
    if not ok:
        return False, {"ply": i + 1, "reason": why, **info}
    sfen = b.sfen()
    return True, {
        "id": problem_id("next", sfen), "type": "next_move", "ply": i + 1, "sfen": sfen,
        "turn": "sente" if b.turn == cshogi.BLACK else "gote", "category": kind,
        "answer": r.lines[0].pv[0], "answer_ja": ja(sfen, r.lines[0].pv[:1])[0],
        "candidates": [{"move": l.pv[0], "score": l.score.to_json(), "winrate": round(l.score.winrate(scale), 4),
                        "depth": l.depth, "nodes": l.nodes, "pv": l.pv, "pv_ja": ja(sfen, l.pv)} for l in r.lines],
        "played": {"move": played, "move_ja": ja(sfen, [played])[0], "score": ps.to_json(),
                   "winrate": round(ps.winrate(scale), 4), "depth": pl.depth, "nodes": pl.nodes, "ms": ms,
                   "refutation": refute, "refutation_ja": ja(bs[i + 1].sfen(), refute)},
        **info, "settled_depth": next_move.settled_depth(r.history)}


def next_moves(game, evals, engine, cfg, scale, log=lambda s: None, done=None):
    """done: 前に調べた {手数: (採用したか, 結果)}。あれば調べ直さずに使う。"""
    nm, an, bs = cfg["next_move"], cfg["analysis"], list(kifu.boards(game))
    mine, counts = [], {}
    for i in range(len(game.moves)):
        if bs[i].turn != game.my_side:
            continue
        kind, drop = next_move.classify(evals[i]["score"], evals[i + 1]["score"], nm, scale)
        counts[kind] = counts.get(kind, 0) + 1
        if kind in next_move.CANDIDATES:
            mine.append((drop, i, kind))
    mine.sort(reverse=True)
    problems, rejected = [], []
    for _, i, kind in sorted(mine[:an["max_verify"]], key=lambda x: x[1]):
        if done and i + 1 in done:
            ok, r = done[i + 1]
        else:
            log(f"  {i + 1}手目を詳しく解析")
            ok, r = verify(game, bs, i, kind, engine, cfg, scale)
        (problems if ok else rejected).append(r)
    return problems, {"my_moves": counts, "candidates": len(mine),
                      "not_verified": max(0, len(mine) - an["max_verify"]), "rejected": rejected}


def tsumes(game, evals, engine, cfg, log=lambda s: None, solver=None):
    """詰みのある局面を探す。同じ側の連続した詰みは、最初の(最も長い)局面だけを使う。"""
    t = cfg["tsume"]
    solver = solver or Solver(t["max_ply"], t["dfpn_nodes"], t["time_limit_s"])
    problems, prev = [], {0: False, 1: False}
    for i, b in enumerate(kifu.boards(game)):
        side = b.turn
        if side != game.my_side and not t["include_opponent"]:
            continue
        r = solver.solve(b.sfen())
        first, prev[side] = not prev[side], r is not None
        if r is None or not first:
            continue
        s = evals[i]["score"]
        agree = s.kind == "mate" and s.winning == (side == game.my_side)
        if not agree:   # 短い解析では詰みに気づかないことがあるので、長めに確認する
            x = engine.analyze(game.start_sfen, game.moves[:i], cfg["analysis"]["verify_ms"] // 3).lines[0].score
            agree = x.kind == "mate" and x.winning
        log(f"  {i}手目の局面: {r['class']} {r['ply'] or '?'}手")
        sfen = b.sfen()
        problems.append({"id": problem_id("mate", sfen), "type": "mate", "ply": i + 1, "sfen": sfen,
                         "turn": "sente" if side == cshogi.BLACK else "gote",
                         "attacker_is_me": side == game.my_side,
                         "mate_played": i < len(game.moves) and bool(r["line"]) and game.moves[i] == r["line"][0],
                         "engine_confirmed": agree, "mate_ply": r["ply"], "class": r["class"],
                         "reasons": r["reasons"], "answer": r["line"], "answer_ja": ja(sfen, r["line"]),
                         "line_is_shortest": r["line_is_shortest"], "pieces_left": r["pieces_left"],
                         "other_solutions": r["other_solutions"], "minor_duals": r["minor_duals"]})
    return problems


def run(game, engine, cfg, engine_name, scale, log=lambda s: None, model=None, solver=None):
    t0 = time.monotonic()
    log("第1段階: 全局面を解析")
    evals = scan(game, engine, cfg["analysis"]["scan_ms"], log)
    t1 = time.monotonic()
    log("第2段階: 次の一手の候補を確認")
    nexts, stats = next_moves(game, evals, engine, cfg, scale, log)
    t2 = time.monotonic()
    log("詰みを確認")
    mates = tsumes(game, evals, engine, cfg, log, solver)
    t3 = time.monotonic()
    return {
        "version": VERSION, "engine": engine_name, "model": model,
        "settings": {k: cfg[k] for k in ("analysis", "next_move", "tsume")},
        "game": {"my_side": "sente" if game.my_side == cshogi.BLACK else "gote", "plies": len(game.moves),
                 "result": None if game.winner is None else ("win" if game.winner == game.my_side else "loss"),
                 "start_sfen": game.start_sfen, "moves": game.moves,
                 "evals": [eval_json(e, scale) for e in evals]},
        "stats": {**stats, "seconds": {"scan": round(t1 - t0, 1), "verify": round(t2 - t1, 1),
                                       "mate": round(t3 - t2, 1), "total": round(t3 - t0, 1)}},
        "problems": nexts + mates}


def reselect(result, engine, cfg, scale, log=lambda s: None):
    """前の基準で作った結果から、今の基準で次の一手を選び直す。全局面の解析と、調べ済みの局面はそのまま使う。"""
    g = result["game"]
    game = kifu.Game(g["start_sfen"], g["moves"], cshogi.BLACK if g["my_side"] == "sente" else cshogi.WHITE, None)
    done = {p["ply"]: (True, p) for p in result["problems"] if p["type"] == "next_move"}
    done |= {x["ply"]: (False, x) for x in result["stats"]["rejected"] if x["reason"] == next_move.LOST}
    evals = [{"score": Score.from_json(e)} for e in g["evals"]]
    nexts, stats = next_moves(game, evals, engine, cfg, scale, log, done)
    mates = [p for p in result["problems"] if p["type"] == "mate"]
    settings = {**result["settings"], "next_move": cfg["next_move"],
                "analysis": {**cfg["analysis"], "scan_ms": result["settings"]["analysis"]["scan_ms"]}}
    result.update(version=VERSION, problems=nexts + mates, settings=settings, stats={**result["stats"], **stats})
    return result
