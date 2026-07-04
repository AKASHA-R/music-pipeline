"""后端工厂：按名字从 config 里加载一个生成后端。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import GenerationBackend
from .http_backend import HTTPBackend

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "backends.yaml"


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    if not path.exists():
        raise FileNotFoundError(
            f"找不到后端配置 {path}。\n"
            f"请 `cp config/backends.example.yaml config/backends.yaml` 后按你的 endpoint 填写。"
        )
    try:
        import yaml
    except ImportError:
        raise RuntimeError("缺少 pyyaml，请 `pip install pyyaml`。")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def get_backend(name: str | None = None, config_path: str | Path | None = None) -> GenerationBackend:
    """
    name=None 时用配置里的 default。
    目前所有后端都走 HTTPBackend（本地 ACE-Step API 与云端同构）；
    以后要加纯本地 Python 进程内后端，在这里按 type 分派即可。
    """
    cfg = load_config(config_path)
    name = name or cfg.get("default")
    if not name:
        raise ValueError("未指定后端，且配置里没有 default。")
    backends = cfg.get("backends", {})
    if name not in backends:
        raise KeyError(f"配置里没有后端 '{name}'。可选：{list(backends)}")
    entry = backends[name]
    btype = entry.get("type", "http")
    if btype == "http":
        return HTTPBackend(name, entry)
    raise ValueError(f"未知后端类型 '{btype}'（当前只实现了 http）。")
