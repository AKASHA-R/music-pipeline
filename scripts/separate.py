"""
Stage: separate —— 用 Demucs 把一首歌拆成 vocals/drums/bass/other 四轨。

为什么必须先分离：下游扒谱在**独立音轨**上的准确率远高于在混音上。
Mac 上 Demucs 走 MPS 或 CPU；一首 3–4 分钟的歌 CPU 几分钟。

实现走 Demucs 的命令行（`python -m demucs`），比 import 内部 API 稳定。
htdemucs = 4 stem（默认，质量最好）。需要吉他/钢琴单独轨可换 htdemucs_6s，
但 6 stem 质量明显下降——默认不用。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from . import contract as C

STEMS = ["vocals", "drums", "bass", "other"]


def _resolve_input(m: C.Manifest, project: str, input_path: str | None) -> Path:
    """separate 可以接 generate 的产物，也可以直接喂一个外部 wav。"""
    if input_path:
        p = Path(input_path).expanduser().resolve()
        if not p.exists():
            raise FileNotFoundError(f"输入音频不存在：{p}")
        return p
    # 默认用 generate 阶段的产物
    gen = m.generate.get("output")
    if gen:
        p = C.abspath(m, gen)
        if p.exists():
            return p
    # 兜底：项目根下的 generated.wav
    p = C.project_path(project) / "generated.wav"
    if p.exists():
        return p
    raise FileNotFoundError(
        "找不到待分离音频。先跑 generate，或用 --input 指定一个 wav。"
    )


def run(
    project: str,
    input_path: str | None = None,
    model: str = "htdemucs",
    device: str = "auto",
) -> C.Manifest:
    if shutil.which("demucs") is None:
        # demucs 装了但没进 PATH 也能用 python -m
        try:
            subprocess.run([sys.executable, "-m", "demucs", "--help"],
                           capture_output=True, check=True)
        except Exception:
            raise RuntimeError(
                "未检测到 demucs。请 `pip install demucs`（见 references/install.md）。"
            )

    m = C.load(project)
    src = _resolve_input(m, project, input_path)
    pdir = C.project_path(project)
    stems_dir = pdir / "stems"
    stems_dir.mkdir(parents=True, exist_ok=True)

    # demucs 会输出到 <out>/<model>/<trackname>/{stem}.wav，先落到临时 out
    raw_out = pdir / "_demucs_raw"
    cmd = [
        sys.executable, "-m", "demucs",
        "-n", model,
        "-o", str(raw_out),
    ]
    if device and device != "auto":
        cmd += ["-d", device]   # "mps" / "cpu" / "cuda"
    cmd.append(str(src))

    print(f"[separate] {' '.join(cmd)}")
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(
            f"Demucs 运行失败（退出码 {e.returncode}）。检查上面的日志"
            f"（常见原因：权重下载中断、内存不足、输入音频损坏）。"
        ) from e

    # 把嵌套目录里的 stem 拍平到 project/stems/
    track = src.stem
    produced = raw_out / model / track
    if not produced.exists():
        # demucs 有时按不同规则命名，兜底扫一遍
        candidates = list((raw_out / model).glob("*"))
        if candidates:
            produced = candidates[0]
    # 不写死 stem 名单：不同模型（htdemucs 4-stem / htdemucs_6s 含 guitar/piano）
    # 产出的轨道数量不同，扫一遍实际产出的 wav 全部拷贝，避免非默认模型的音轨被静默丢弃。
    produced_wavs = sorted(produced.glob("*.wav")) if produced.exists() else []
    unexpected = [f.stem for f in produced_wavs if f.stem not in STEMS]
    if unexpected:
        print(f"[separate] 检测到默认名单之外的音轨（model={model}）：{unexpected}，一并拷贝。")
    for srcf in produced_wavs:
        dstf = stems_dir / srcf.name
        shutil.copy2(srcf, dstf)
        m.stems[srcf.stem] = C.rel(m, dstf)

    shutil.rmtree(raw_out, ignore_errors=True)

    if not m.stems:
        raise RuntimeError("Demucs 没产出任何 stem，检查上面的日志。")

    m.mark("separate", f"model={model} -> {len(m.stems)} stems")
    C.save(m)
    return m
