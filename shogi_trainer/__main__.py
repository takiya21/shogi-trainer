import argparse
import json
import sys
from pathlib import Path

import cshogi

from . import config, kifu, pipeline
from .usi import Engine


def main():
    ap = argparse.ArgumentParser(prog="shogi_trainer", description="棋譜1局を解析し、問題をJSONに出力する")
    ap.add_argument("kifu", help="KIF / KI2 / CSA の棋譜")
    ap.add_argument("-o", "--out", help="出力先(既定: out/game-<棋譜の指紋>.json)")
    ap.add_argument("--side", choices=["sente", "gote"], help="自分の側(省略時は対局者名で判定)")
    ap.add_argument("--config", help="config.local.toml の代わりに使う設定")
    a = ap.parse_args()
    cfg = config.load(a.config)
    side = {"sente": cshogi.BLACK, "gote": cshogi.WHITE, None: None}[a.side]
    try:
        game = kifu.load(a.kifu, cfg["player"]["names"], side)
        _, ec = config.engine_config(cfg)
        log = lambda s: print(s, file=sys.stderr, flush=True)
        with Engine(ec["path"], ec.get("options")) as e:
            result = pipeline.run(game, e, cfg, e.name, ec["winrate_scale"], log, ec.get("model"))
    except (ValueError, FileNotFoundError, RuntimeError, TimeoutError) as err:
        sys.exit(f"エラー: {err}")
    # ファイル名には対局者名が入り得るので、元の棋譜名は使わない
    name = pipeline.problem_id("game", " ".join(game.moves) + " x")
    out = Path(a.out) if a.out else config.ROOT / "out" / f"{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    ps = result["problems"]
    count = lambda **kw: sum(all(p.get(k) == v for k, v in kw.items()) for p in ps)
    print(f"{out}\n次の一手 {count(type='next_move')}問 / 詰将棋 {count(**{'class': 'tsume'})}問 / "
          f"実戦の詰み {count(**{'class': 'real_mate'})}件 / 判定不能 {count(**{'class': 'undetermined'})}件 / "
          f"{result['stats']['seconds']['total']}秒")


if __name__ == "__main__":
    main()
