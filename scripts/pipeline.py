#!/usr/bin/env python3
"""
song-pipeline 编排器。

链路：generate（可插拔后端） -> separate（Demucs） -> transcribe（Basic Pitch+madmom）
每个 stage 都能单独跑、单独看中间产物。真正需要人把关的是 transcribe 的输出。

用法示例：
  # 全链路（纯文本生成）
  python -m scripts.pipeline run-all --project ./demo \
      --prompt "moody city-pop, 90 bpm, female vocal, rhodes, slap bass"

  # 全链路（喂参考歌）
  python -m scripts.pipeline run-all --project ./demo \
      --prompt "same vibe, brighter chorus" --reference ~/refs/himawari_ref.wav

  # 只跑生成，切到云端后端
  python -m scripts.pipeline generate --project ./demo --prompt "..." --backend cloud_runpod

  # 拿一首已有的 wav 直接进拆解（跳过生成）
  python -m scripts.pipeline separate  --project ./demo --input ~/some_song.wav
  python -m scripts.pipeline transcribe --project ./demo

  # 看清单当前状态
  python -m scripts.pipeline status --project ./demo
"""
from __future__ import annotations

import argparse
import json
import sys

from . import contract as C
from . import generate as g_stage
from . import separate as s_stage
from . import transcribe as t_stage


def _parse_kv(items: list[str] | None) -> dict:
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit(f"--param 需要 key=value 形式，收到：{it}")
        k, v = it.split("=", 1)
        # 尝试转数字/布尔，失败就当字符串
        for cast in (int, float):
            try:
                v = cast(v); break
            except ValueError:
                pass
        if v in ("true", "false"):
            v = (v == "true")
        out[k] = v
    return out


def cmd_generate(a):
    m = g_stage.run(
        project=a.project, prompt=a.prompt, reference=a.reference,
        duration=a.duration, backend=a.backend, config_path=a.config,
        lora=a.lora, extra_params=_parse_kv(a.param),
    )
    print(f"✓ generate -> {C.abspath(m, m.generate['output'])}")


def cmd_separate(a):
    m = s_stage.run(project=a.project, input_path=a.input,
                    model=a.model, device=a.device)
    print(f"✓ separate -> {len(m.stems)} stems: {list(m.stems)}")


def cmd_transcribe(a):
    m = t_stage.run(project=a.project, stems=a.stems)
    print(f"✓ transcribe -> midi={list(m.midi)}  "
          f"bpm={m.rhythm.get('bpm')}  "
          f"key={m.key.get('tonic')}{m.key.get('mode','')}  "
          f"chords={len(m.chords)}")


def cmd_run_all(a):
    print("=== generate ===")
    cmd_generate(a)
    print("=== separate ===")
    sep = argparse.Namespace(project=a.project, input=None,
                             model=a.model, device=a.device)
    cmd_separate(sep)
    print("=== transcribe ===")
    tr = argparse.Namespace(project=a.project, stems=None)
    cmd_transcribe(tr)
    print("\n全链完成。下一步：人工核对 midi/analysis.json，再把 stems+MIDI 导进 DAW。")


def cmd_status(a):
    m = C.load(a.project)
    print(json.dumps({
        "project": m.project_dir,
        "stages_done": m.stages_done,
        "has_generated": bool(m.generate.get("output")),
        "stems": list(m.stems),
        "midi": list(m.midi),
        "bpm": m.rhythm.get("bpm"),
        "key": f"{m.key.get('tonic','?')}{m.key.get('mode','')}",
        "n_chords": len(m.chords),
    }, ensure_ascii=False, indent=2))
    if m.log:
        print("\n--- log ---")
        for line in m.log:
            print(line)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="song-pipeline", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_gen_args(sp):
        sp.add_argument("--prompt", required=True, help="文本描述（风格/情绪/乐器/BPM）")
        sp.add_argument("--reference", help="可选：参考音频（走 cover/audio-to-audio）")
        sp.add_argument("--duration", type=float, help="目标时长（秒）")
        sp.add_argument("--backend", help="后端名（默认取配置里的 default）")
        sp.add_argument("--config", help="后端配置文件路径（默认 config/backends.yaml）")
        sp.add_argument("--lora", help="LoRA 权重路径（云端训完拿回来的 .lora，推理时挂载）")
        sp.add_argument("--param", action="append", help="透传后端参数 key=value，可重复")

    def add_sep_args(sp):
        sp.add_argument("--input", help="直接指定待分离 wav（跳过 generate）")
        sp.add_argument("--model", default="htdemucs", help="Demucs 模型（默认 htdemucs 4-stem）")
        sp.add_argument("--device", default="auto", help="auto/mps/cpu/cuda")

    g = sub.add_parser("generate", help="生成音频")
    g.add_argument("--project", required=True); add_gen_args(g)
    g.set_defaults(func=cmd_generate)

    s = sub.add_parser("separate", help="Demucs 分轨")
    s.add_argument("--project", required=True); add_sep_args(s)
    s.set_defaults(func=cmd_separate)

    t = sub.add_parser("transcribe", help="扒 MIDI + 节奏/和弦/调性")
    t.add_argument("--project", required=True)
    t.add_argument("--stems", nargs="*", help="只扒指定 stems（默认 vocals/bass/other）")
    t.set_defaults(func=cmd_transcribe)

    r = sub.add_parser("run-all", help="generate -> separate -> transcribe 全链")
    r.add_argument("--project", required=True)
    add_gen_args(r); add_sep_args(r)
    r.set_defaults(func=cmd_run_all)

    st = sub.add_parser("status", help="打印清单当前状态")
    st.add_argument("--project", required=True)
    st.set_defaults(func=cmd_status)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (RuntimeError, FileNotFoundError, KeyError, ValueError) as e:
        print(f"✗ {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
