"""フォルダの棋譜をまとめて解析する。済んだ棋譜は飛ばすので、止めても続きから再開できる。

使い方: python -m shogi_trainer.batch /mnt/c/Data/shogi/kifu [--scan-ms 2000]
"""
import argparse
import json
import time
from pathlib import Path

from . import config, kifu, pipeline, site_data
from .usi import Engine

EXTS = {".kif", ".kifu", ".ki2", ".csa"}


def out_name(game):
    """棋譜の中身から決まる名前。ファイル名(対局者名が入り得る)は使わない。"""
    return pipeline.problem_id("game", " ".join(game.moves) + " x") + ".json"


def pending(folder, out, names, log=print):
    """まだ解析していない (ファイル, 棋譜) を返す。読めないものは飛ばして知らせる。"""
    todo, seen = [], set()
    for f in sorted(Path(folder).iterdir()):
        if f.suffix.lower() not in EXTS:
            continue
        try:
            g = kifu.load(f, names)
        except ValueError as e:
            log(f"読めません {f.name}: {e}")
            continue
        n = out_name(g)
        if n not in seen and not (out / n).exists():
            todo.append((f, g))
        seen.add(n)
    return todo


def save(path, result):
    """書きかけのファイルを「済み」と間違えないように、書き終えてから名前を付ける。"""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)


def main():
    ap = argparse.ArgumentParser(prog="shogi_trainer.batch")
    ap.add_argument("folder")
    ap.add_argument("--scan-ms", type=int, help="全局面を調べるときの1手の時間")
    ap.add_argument("--limit", type=int, help="今回解析する局数")
    a = ap.parse_args()
    cfg = config.load()
    if a.scan_ms:
        cfg["analysis"]["scan_ms"] = a.scan_ms
    out = config.ROOT / "out"
    out.mkdir(exist_ok=True)
    say = lambda s: print(time.strftime("%H:%M ") + s, flush=True)
    todo = pending(a.folder, out, cfg["player"]["names"], say)[:a.limit]
    say(f"{len(todo)}局・{sum(len(g.moves) for _, g in todo)}手を解析します")
    _, ec = config.engine_config(cfg)
    site_data.main()
    old = [f for f in sorted(out.glob("game-*.json")) if json.loads(f.read_text("utf-8"))["version"] < pipeline.VERSION]
    for i, f in enumerate(old, 1):
        r = json.loads(f.read_text("utf-8"))
        n = len(r["problems"])
        if n:
            with Engine(ec["path"], ec.get("options")) as e:
                pipeline.recheck(r, e, cfg, ec["winrate_scale"])
                r.update(engine=e.name, model=ec.get("model"))
        r["version"] = pipeline.VERSION
        save(f, r)
        say(f"深さを補う {i}/{len(old)}: 問題 {n} → {len(r['problems'])}")
        site_data.main()
    for i, (f, g) in enumerate(todo, 1):
        with Engine(ec["path"], ec.get("options")) as e:
            r = pipeline.run(g, e, cfg, e.name, ec["winrate_scale"], model=ec.get("model"))
        save(out / out_name(g), r)
        kinds = [p["type"] for p in r["problems"]]
        say(f"{i}/{len(todo)} {f.name} {len(g.moves)}手: 次の一手{kinds.count('next_move')} "
            f"詰み{kinds.count('mate')} ({r['stats']['seconds']['total']:.0f}秒)")
        site_data.main()      # 途中でも、終わった分はサイトで解けるようにする


if __name__ == "__main__":
    main()
