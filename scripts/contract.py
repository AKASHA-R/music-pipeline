"""
song.json —— 贯穿整条链路的项目清单（数据契约）。

设计原则：每个 stage 读它、往里写、并落地文件工件。
任何一步都能独立运行、独立检查——这是扒谱链的命门，
因为自动扒谱必然有错，你需要在阶段之间插人工 QA，而不是黑盒跑到底。

一个 project 就是磁盘上的一个目录：
    myproject/
    ├── song.json                     <- 本模块管理的清单
    ├── generated.wav                 <- generate 阶段产物
    ├── stems/{vocals,drums,bass,other}.wav   <- separate 阶段产物
    └── midi/                         <- transcribe 阶段产物
        ├── vocals.mid  bass.mid  other.mid
        └── analysis.json             <- bpm / key / chords / structure
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
MANIFEST_NAME = "song.json"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


@dataclass
class Manifest:
    """song.json 的内存表示。字段随 stage 逐步填充。"""
    schema_version: int = SCHEMA_VERSION
    project_dir: str = ""
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    # 每个 stage 完成后往这里盖戳，方便 orchestrator 判断从哪继续
    stages_done: list[str] = field(default_factory=list)

    # --- generate 阶段 ---
    generate: dict[str, Any] = field(default_factory=dict)
    # 例: {"backend": "acestep_local", "prompt": "...",
    #      "reference": "ref.wav" | None, "duration": 180,
    #      "output": "generated.wav", "params": {...}}

    # --- separate 阶段 ---
    stems: dict[str, str] = field(default_factory=dict)
    # 例: {"vocals": "stems/vocals.wav", "drums": "...", ...}

    # --- transcribe 阶段 ---
    rhythm: dict[str, Any] = field(default_factory=dict)   # bpm / downbeats / time_sig
    key: dict[str, Any] = field(default_factory=dict)      # tonic / mode / confidence
    chords: list[dict[str, Any]] = field(default_factory=list)   # [{start,end,symbol}]
    structure: list[dict[str, Any]] = field(default_factory=list)  # [{label,start,end}]
    midi: dict[str, str] = field(default_factory=dict)     # {"vocals":"midi/vocals.mid",...}

    # 留给下游（Claude 写编曲蓝图时用）
    blueprint: dict[str, Any] = field(default_factory=dict)

    # 每一步都记一句人话，便于回看链路发生了什么
    log: list[str] = field(default_factory=list)

    def mark(self, stage: str, note: str = "") -> None:
        if stage not in self.stages_done:
            self.stages_done.append(stage)
        self.updated_at = _now()
        if note:
            self.log.append(f"[{_now()}] {stage}: {note}")

    def done(self, stage: str) -> bool:
        return stage in self.stages_done


def project_path(project_dir: str | Path) -> Path:
    return Path(project_dir).expanduser().resolve()


def manifest_path(project_dir: str | Path) -> Path:
    return project_path(project_dir) / MANIFEST_NAME


def load(project_dir: str | Path) -> Manifest:
    """载入已有 song.json；不存在则创建一个空清单。"""
    p = manifest_path(project_dir)
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        m = Manifest(**{k: v for k, v in data.items() if k in Manifest().__dict__})
        m.project_dir = str(project_path(project_dir))
        return m
    m = Manifest(project_dir=str(project_path(project_dir)))
    return m


def save(m: Manifest) -> Path:
    pdir = project_path(m.project_dir)
    pdir.mkdir(parents=True, exist_ok=True)
    m.updated_at = _now()
    p = pdir / MANIFEST_NAME
    p.write_text(json.dumps(asdict(m), ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def rel(m: Manifest, path: str | Path) -> str:
    """把绝对路径转成相对 project_dir 的相对路径，存进清单里更干净。"""
    try:
        return str(Path(path).resolve().relative_to(project_path(m.project_dir)))
    except ValueError:
        return str(path)


def abspath(m: Manifest, rel_path: str) -> Path:
    return project_path(m.project_dir) / rel_path
