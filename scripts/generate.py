"""
Stage: generate —— 按需生成歌曲（可插拔后端：本地 ACE-Step / 云端）。

支持两种输入路径，对应你说的"喂歌"里的两条线：
  1) 纯文本生成：只给 prompt
  2) 参考生成：给 prompt + --reference some.wav
     （对应 ACE-Step 的 cover / audio-to-audio，推理时条件控制，不动权重）

注意："训练/LoRA" 不在本 stage 里——LoRA 训练在 24GB Mac 上不可靠，
     应在云端跑完把 .lora 文件拿回来，通过 --lora 透传给后端在推理时挂载。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import contract as C
from .backends import get_backend


def run(
    project: str,
    prompt: str,
    reference: str | None = None,
    duration: float | None = None,
    backend: str | None = None,
    config_path: str | None = None,
    lora: str | None = None,
    extra_params: dict[str, Any] | None = None,
) -> C.Manifest:
    m = C.load(project)
    pdir = C.project_path(project)
    pdir.mkdir(parents=True, exist_ok=True)

    be = get_backend(backend, config_path)
    if not be.health():
        raise RuntimeError(
            f"后端 '{be.name}' 探活失败。\n"
            f"- 本地 ACE-Step：先启动 API server（start_api_server_macos.sh）。\n"
            f"- 云端：检查 base_url / api_key / 实例是否在跑。"
        )

    params: dict[str, Any] = dict(extra_params or {})
    if lora:
        # LoRA 路径透传给后端（字段名各家不同，必要时在 field_map/extra 里对齐）
        params.setdefault("lora_path", lora)

    out_path = pdir / "generated.wav"
    be.generate(
        prompt=prompt,
        out_path=out_path,
        reference_audio=reference,
        duration=duration,
        params=params or None,
    )

    m.generate = {
        "backend": be.name,
        "prompt": prompt,
        "reference": reference,
        "duration": duration,
        "lora": lora,
        "output": C.rel(m, out_path),
        "params": params,
    }
    m.mark("generate", f"backend={be.name}, ref={'yes' if reference else 'no'} -> generated.wav")
    C.save(m)
    return m
