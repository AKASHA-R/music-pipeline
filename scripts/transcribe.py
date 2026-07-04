"""
Stage: transcribe —— 把 stems 转成 MIDI + 节奏/和弦/调性/曲式分析。

拆成几个子任务，各自独立、各有精度边界（诚实标注在下方）：
  - 旋律/音高 -> Basic Pitch（逐 stem，audio->MIDI）
      边界：单音/轻复调可用；密集复调（钢琴柱式和弦、失真吉他）明显掉链子。
  - 鼓          -> 不做精确扒谱。开源无好方案，最多 onset 检测。这里跳过 drums.mid。
  - BPM/小节线  -> madmom downbeat tracker
  - 和弦        -> madmom chord recognizer（major/minor 约七八成，七和弦常错）
  - 调性        -> librosa/music21

所有精度天花板都是累积的——阶段间人工 QA 不是可选项。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import contract as C

# transcribe 默认对这几轨扒 MIDI；drums 不扒（无好方案），mix 不在此列
MELODIC_STEMS = ["vocals", "bass", "other"]


# ---------------------------------------------------------------- 旋律 MIDI
def _basic_pitch_to_midi(audio_path: Path, midi_out: Path) -> bool:
    """用 Basic Pitch 把单轨音频转成 MIDI，写到 midi_out。成功返回 True。"""
    try:
        from basic_pitch.inference import predict
        from basic_pitch import ICASSP_2022_MODEL_PATH
    except ImportError:
        raise RuntimeError(
            "未安装 basic-pitch。请 `pip install basic-pitch`（见 references/install.md）。"
        )
    try:
        model_output, midi_data, note_events = predict(
            str(audio_path), ICASSP_2022_MODEL_PATH
        )
    except Exception as e:  # 某些空/静音轨会抛错，不该让整条链挂掉
        print(f"[transcribe] Basic Pitch 在 {audio_path.name} 上失败：{e}")
        return False
    midi_out.parent.mkdir(parents=True, exist_ok=True)
    midi_data.write(str(midi_out))
    return True


# ---------------------------------------------------------------- BPM / 小节线
def _madmom_rhythm(audio_path: Path) -> dict[str, Any]:
    try:
        from madmom.features.downbeats import (
            RNNDownBeatProcessor, DBNDownBeatTrackingProcessor
        )
    except Exception as e:
        # 不只捕获 ImportError：madmom 的 Cython 扩展在 numpy ABI 不兼容时，
        # import 期可能抛 AttributeError/ValueError 等其他异常，同样应降级而非崩链路。
        print(f"[transcribe] madmom 不可用，跳过节奏分析：{e}（见 references/install.md 的坑）。")
        return {}
    try:
        act = RNNDownBeatProcessor()(str(audio_path))
        proc = DBNDownBeatTrackingProcessor(beats_per_bar=[3, 4], fps=100)
        beats = proc(act)   # ndarray: [[time, beat_position], ...]
        downbeats = [float(t) for t, pos in beats if int(pos) == 1]
        times = [float(t) for t, _ in beats]
        bpm = None
        if len(times) > 1:
            import statistics
            iois = [b - a for a, b in zip(times, times[1:])]
            med = statistics.median(iois)
            if med > 0:
                bpm = round(60.0 / med, 1)
        return {"bpm": bpm, "downbeats": downbeats, "n_beats": len(times)}
    except Exception as e:
        print(f"[transcribe] madmom 节奏分析失败：{e}")
        return {}


# ---------------------------------------------------------------- 和弦
def _madmom_chords(audio_path: Path) -> list[dict[str, Any]]:
    try:
        from madmom.features.chords import (
            DeepChromaChordRecognitionProcessor
        )
        from madmom.audio.chroma import DeepChromaProcessor
    except Exception as e:
        print(f"[transcribe] madmom 不可用，跳过和弦识别：{e}（见 references/install.md 的坑）。")
        return []
    try:
        dcp = DeepChromaProcessor()
        decode = DeepChromaChordRecognitionProcessor()
        chroma = dcp(str(audio_path))
        chords = decode(chroma)   # [(start, end, label), ...]
        return [
            {"start": float(s), "end": float(e), "symbol": str(lab)}
            for s, e, lab in chords
        ]
    except Exception as e:
        print(f"[transcribe] madmom 和弦识别失败：{e}")
        return []


# ---------------------------------------------------------------- 调性
def _librosa_key(audio_path: Path) -> dict[str, Any]:
    try:
        import librosa
        import numpy as np
    except ImportError:
        return {}
    try:
        y, sr = librosa.load(str(audio_path), sr=None, mono=True)
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        profile = chroma.mean(axis=1)
        pitch_classes = ["C", "C#", "D", "D#", "E", "F",
                         "F#", "G", "G#", "A", "A#", "B"]
        tonic = pitch_classes[int(profile.argmax())]
        # 粗判大小调：三度是大三度还是小三度能量更高
        import numpy as np
        idx = int(profile.argmax())
        major_third = profile[(idx + 4) % 12]
        minor_third = profile[(idx + 3) % 12]
        mode = "major" if major_third >= minor_third else "minor"
        conf = float(profile.max() / (profile.sum() + 1e-9))
        return {"tonic": tonic, "mode": mode, "confidence": round(conf, 3)}
    except Exception as e:
        print(f"[transcribe] librosa 调性分析失败：{e}")
        return {}


# ---------------------------------------------------------------- 主流程
def run(
    project: str,
    stems: list[str] | None = None,
    chord_source: str = "other",
    rhythm_source: str = "drums",
) -> C.Manifest:
    m = C.load(project)
    if not m.stems:
        raise RuntimeError("清单里没有 stems，先跑 separate。")

    pdir = C.project_path(project)
    midi_dir = pdir / "midi"
    midi_dir.mkdir(parents=True, exist_ok=True)

    # 1) 逐 stem 扒旋律 MIDI
    target_stems = stems or [s for s in MELODIC_STEMS if s in m.stems]
    for stem in target_stems:
        audio = C.abspath(m, m.stems[stem])
        midi_out = midi_dir / f"{stem}.mid"
        if _basic_pitch_to_midi(audio, midi_out):
            m.midi[stem] = C.rel(m, midi_out)

    # 2) 节奏：优先用 drums 轨（律动最清晰），没有就用混音/其他轨
    rhythm_audio = None
    for cand in [rhythm_source, "drums", "other"]:
        if cand in m.stems:
            rhythm_audio = C.abspath(m, m.stems[cand])
            break
    if rhythm_audio:
        m.rhythm = _madmom_rhythm(rhythm_audio)

    # 3) 和弦：优先用 other（含钢琴/吉他等和声乐器）
    chord_audio = None
    for cand in [chord_source, "other", "vocals"]:
        if cand in m.stems:
            chord_audio = C.abspath(m, m.stems[cand])
            break
    if chord_audio:
        m.chords = _madmom_chords(chord_audio)

    # 4) 调性：用 other 或 vocals
    key_audio = chord_audio
    if key_audio:
        m.key = _librosa_key(key_audio)

    # 5) 把分析结果单独落一份 analysis.json，便于人工核对
    analysis = {
        "rhythm": m.rhythm, "key": m.key,
        "chords": m.chords, "structure": m.structure,
    }
    (midi_dir / "analysis.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    note = (f"midi={list(m.midi)} bpm={m.rhythm.get('bpm')} "
            f"key={m.key.get('tonic')}{m.key.get('mode','')} chords={len(m.chords)}")
    m.mark("transcribe", note)
    C.save(m)
    return m
