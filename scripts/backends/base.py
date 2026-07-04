"""
生成后端抽象层。

关键设计：本地 ACE-Step 和云端共用同一个接口，只差配置。
- 本地：ACE-Step 自带 REST API server（start_api_server_macos.sh，默认 localhost:8001）
- 云端：RunPod / WaveSpeedAI / 自建 endpoint

上层链路只认 GenerationBackend.generate(...) 这个方法，不关心它在哪跑。
所以"太慢就切云"= 改一行配置里的 base_url，不动链路代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class GenerationBackend(ABC):
    """所有生成后端的统一契约。"""

    name: str = "base"

    @abstractmethod
    def generate(
        self,
        prompt: str,
        out_path: str | Path,
        reference_audio: str | Path | None = None,
        duration: float | None = None,
        params: dict[str, Any] | None = None,
    ) -> Path:
        """
        生成一段音频并写到 out_path，返回该路径。

        prompt          文本描述（风格/情绪/乐器/BPM 等）
        reference_audio 可选。走"参考"路径时的源音频（对应 ACE-Step 的
                        cover / repaint / audio-to-audio 源）。None = 纯文本生成。
        duration        目标时长（秒）。走 reference 时通常被源音频长度锁定。
        params          后端特定的额外参数（采样步数、CFG、seed、LoRA 路径等），
                        透传，不在本层做语义约束。
        """
        raise NotImplementedError

    def health(self) -> bool:
        """可选：探活。云端切换前先 ping 一下，避免链路跑到一半才发现连不上。"""
        return True
