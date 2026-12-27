import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path=None):
    cfg = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
    local = Path(path) if path else ROOT / "config.local.toml"
    if path or local.exists():
        cfg = _merge(cfg, tomllib.loads(local.read_text("utf-8")))
    return cfg


def engine_config(cfg):
    name = cfg["engine"]["use"]
    return name, cfg["engines"][name]
