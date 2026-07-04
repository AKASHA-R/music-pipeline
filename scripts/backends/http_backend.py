"""
配置驱动的 HTTP 生成后端。

本地 ACE-Step API 和云端 endpoint 都是 HTTP，差别只在：
  - base_url
  - 请求字段叫什么名字（各家 API 的 prompt/duration/... 命名不同）
  - 响应怎么拿到音频（直接返回 wav 字节 / 返回 url / 返回 job_id 轮询）

所以这里不写死任何一家的 schema，而是用 field_map + response 配置去适配。
你在 config/backends.yaml 里填一次，之后本地/云端只是选不同的 backend 名。

⚠️ ACE-Step 的确切请求/响应 schema 请以它自己的 API 文档为准
   （启动 API server 后一般在 http://localhost:8001/docs）。
   本文件给的是通用骨架 + 一份 ACE-Step 的**示例**映射（见 config 示例），
   第一次接的时候按实际 schema 校正 field_map 即可，不需要改这里的代码。
"""
from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

from .base import GenerationBackend

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None


def _need_requests() -> None:
    if requests is None:
        raise RuntimeError(
            "缺少依赖 requests。请先 `pip install requests`（见 references/install.md）。"
        )


class HTTPBackend(GenerationBackend):
    def __init__(self, name: str, cfg: dict[str, Any]):
        """
        cfg 结构（见 config/backends.example.yaml）：
          base_url:        "http://localhost:8001"
          generate_path:   "/generate"
          api_key:         null | "..."          # 云端可能需要
          timeout:         600
          field_map:       # 把我们的规范参数 → 该 endpoint 的字段名
            prompt:        "caption"
            reference:     "src_audio"
            duration:      "duration"
          extra:           {}                    # 每次请求都带上的固定参数
          response:
            mode:          "bytes" | "url" | "poll"
            audio_field:   "audio"               # url/poll 模式下音频地址所在字段
            job_field:     "id"                  # poll 模式下 job id 字段
            poll_path:     "/result/{job_id}"    # poll 模式
            poll_interval: 3
        """
        self.name = name
        self.base_url = cfg["base_url"].rstrip("/")
        self.generate_path = cfg.get("generate_path", "/generate")
        self.api_key = cfg.get("api_key")
        self.timeout = cfg.get("timeout", 600)
        self.field_map = cfg.get("field_map", {})
        self.extra = cfg.get("extra", {})
        self.response_cfg = cfg.get("response", {"mode": "bytes"})

    # --- 内部工具 ---
    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _fname(self, key: str, default: str) -> str:
        return self.field_map.get(key, default)

    def health(self) -> bool:
        _need_requests()
        try:
            r = requests.get(self.base_url, timeout=10)
            return r.status_code < 500
        except Exception:
            return False

    # --- 主流程 ---
    def generate(
        self,
        prompt: str,
        out_path: str | Path,
        reference_audio: str | Path | None = None,
        duration: float | None = None,
        params: dict[str, Any] | None = None,
    ) -> Path:
        _need_requests()
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        payload: dict[str, Any] = dict(self.extra)
        payload[self._fname("prompt", "prompt")] = prompt
        if duration is not None:
            payload[self._fname("duration", "duration")] = duration
        if reference_audio is not None:
            # 走"参考/cover"路径：多数 API 收 base64 或可访问 url。
            # 这里默认 base64；若你的 endpoint 要 url，改 field_map/extra 处理即可。
            ref_b64 = base64.b64encode(Path(reference_audio).read_bytes()).decode()
            payload[self._fname("reference", "reference_audio")] = ref_b64
        if params:
            payload.update(params)   # LoRA 路径、seed、steps、cfg 等透传

        url = self.base_url + self.generate_path
        try:
            resp = requests.post(url, json=payload, headers=self._headers(), timeout=self.timeout)
            resp.raise_for_status()

            mode = self.response_cfg.get("mode", "bytes")
            if mode == "bytes":
                out_path.write_bytes(resp.content)
            elif mode == "url":
                audio_url = _dig(resp.json(), self.response_cfg["audio_field"])
                self._download(audio_url, out_path)
            elif mode == "poll":
                job_id = _dig(resp.json(), self.response_cfg["job_field"])
                audio_url = self._poll(job_id)
                self._download(audio_url, out_path)
            else:
                raise ValueError(f"未知 response.mode: {mode}")
        except (requests.exceptions.RequestException, TimeoutError) as e:
            # 网络/超时/HTTP错误在首次接后端时几乎是预期会发生的事（field_map对不上、
            # endpoint未启动等），统一转成 RuntimeError 走 pipeline.py 的友好错误提示，
            # 而不是把 requests 的裸堆栈甩给用户。
            raise RuntimeError(f"生成后端 '{self.name}' 请求失败：{e}") from e

        if not out_path.exists() or out_path.stat().st_size == 0:
            raise RuntimeError(f"生成失败：{out_path} 为空。检查 endpoint 与 field_map。")
        return out_path

    def _poll(self, job_id: str) -> str:
        _need_requests()
        path = self.response_cfg["poll_path"].format(job_id=job_id)
        interval = self.response_cfg.get("poll_interval", 3)
        url = self.base_url + path
        for _ in range(int(self.timeout / interval)):
            r = requests.get(url, headers=self._headers(), timeout=30)
            r.raise_for_status()
            data = r.json()
            audio = _dig(data, self.response_cfg["audio_field"], allow_missing=True)
            if audio:
                return audio
            time.sleep(interval)
        raise TimeoutError(f"轮询超时：job {job_id}")

    def _download(self, url: str, out_path: Path) -> None:
        _need_requests()
        r = requests.get(url, headers=self._headers(), timeout=self.timeout, stream=True)
        r.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(8192):
                f.write(chunk)


def _dig(obj: Any, dotted: str, allow_missing: bool = False) -> Any:
    """按 'a.b.c' 从嵌套 dict 取值。"""
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            if allow_missing:
                return None
            raise KeyError(f"响应里找不到字段：{dotted}")
    return cur
