---
name: song-pipeline
description: >
  端到端"生成歌曲 → 拆解成 stems 音频谱 + MIDI"的本地链路。生成后端可插拔（本地
  ACE-Step / 云端同构，改配置即切换），拆解全部本地确定性执行（Demucs 分轨 +
  Basic Pitch 扒旋律 MIDI + madmom 出 BPM/和弦 + librosa 出调性）。凡用户提到：按需生成
  歌曲、喂参考歌生成、把生成的歌拆成音轨/MIDI、扒谱、audio-to-audio/cover、给歌做分轨、
  提取和弦/BPM/调性、或想把一首音频变成可在 DAW 里编辑的 MIDI/stems 素材时，都应使用此技能。
  即使用户只是说"帮我生成一首再拆开""这首歌的和弦扒一下""分个轨转成 midi"，只要涉及
  音乐生成或音频→符号的拆解，就启用。注意区分"参考"（推理时条件控制，本地可行）与
  "训练"（LoRA，24GB Mac 不可靠，应上云）——本技能只做前者的推理与拆解。
---

# song-pipeline

把"先生成、再拆解"这条链路固化下来。方向刻意反转过：不是去扒解任意输入歌，
而是先用生成模型产出一首**可控、干净**的歌，再对它做分轨和扒谱——生成音频比
任意混音干净，拆解精度天然更高。

## 何时用 / 不用

- **用**：生成歌曲（文本或参考音频驱动）、把音频拆成 stems、把 stems 扒成 MIDI、
  提取 BPM/和弦/调性、为 DAW 制作准备可编辑素材。
- **不在本技能里做**：LoRA 训练。训练在 24GB Apple Silicon 上不可靠
  （官方 Mac 门槛 ~36GB，24GB 有实测失败）。训练请在云端跑，把 `.lora`
  文件拿回来，通过 `generate --lora <path>` 在**推理时**挂载。

## 三个必须先讲清的边界（不要让用户误判）

1. **"先生成再拆"没有绕过 MIDI 扒谱的精度问题**。生成音频再干净，Basic Pitch
   对密集复调（钢琴柱式和弦、失真吉他）和鼓依然扒不准。它优化的是输入质量，
   不是扒谱算法本身。旋律线可用，密集轨需人工修。
2. **鼓不做精确扒谱**。开源无好方案，本链路对 drums 只出音频 stem，不出 MIDI。
3. **精度是累积的**：扒谱 ~七八成 × 和弦 ~七八成，误差会叠。**阶段间人工 QA
   不是可选项**——每跑完 transcribe，先让用户核对 `midi/analysis.json` 再往下走。

## 链路与数据契约

三个 stage，各自独立可跑、可回看中间产物：

```
generate（可插拔后端） → separate（Demucs 4-stem） → transcribe（Basic Pitch + madmom + librosa）
```

贯穿全链的是项目目录里的 `song.json`（数据契约，见 `scripts/contract.py`）。
每个 stage 读它、往里写、并落地文件工件。项目目录布局：

```
<project>/
├── song.json                 # 累积清单
├── generated.wav             # generate 产物
├── stems/{vocals,drums,bass,other}.wav
└── midi/
    ├── vocals.mid  bass.mid  other.mid
    └── analysis.json         # bpm / key / chords / structure —— 人工核对看这个
```

## 首次使用前

依赖较重且有坑（尤其 madmom），**先读 `references/install.md` 按步骤装环境**，
再 `cp config/backends.example.yaml config/backends.yaml` 并按实际 endpoint 填写。
后端字段映射的细节见 `references/backends.md`。

## 标准操作

所有命令从 skill 根目录以模块方式运行（`python -m scripts.pipeline ...`）。

**全链路（纯文本生成）**
```bash
python -m scripts.pipeline run-all --project ./demo \
  --prompt "moody city-pop, 90 bpm, female vocal, rhodes, slap bass"
```

**全链路（喂参考歌——对应用户的"喂歌"需求，走 cover/audio-to-audio）**
```bash
python -m scripts.pipeline run-all --project ./demo \
  --prompt "same vibe, brighter chorus" \
  --reference ~/refs/himawari_ref.wav
```

**分步跑（推荐——每步都停下让用户看产物）**
```bash
python -m scripts.pipeline generate   --project ./demo --prompt "..."
python -m scripts.pipeline separate   --project ./demo
python -m scripts.pipeline transcribe --project ./demo
python -m scripts.pipeline status     --project ./demo    # 看清单状态
```

**跳过生成、直接拆一首已有的 wav**
```bash
python -m scripts.pipeline separate   --project ./demo --input ~/some_song.wav
python -m scripts.pipeline transcribe --project ./demo
```

**切换本地/云端后端**（太慢就切云）
```bash
python -m scripts.pipeline generate --project ./demo --prompt "..." --backend cloud_runpod
# 或改 config/backends.yaml 里的 default 一行
```

**挂载云端训好的 LoRA（推理时）**
```bash
python -m scripts.pipeline generate --project ./demo --prompt "..." --lora ~/loras/himawari.lora
```

## 跑完之后

1. 打开 `midi/analysis.json`，核对 BPM / 调性 / 和弦是否离谱——这是全链最容易错的地方。
2. 把 `stems/*.wav`（音频谱）和 `midi/*.mid` 导进 DAW（Logic）继续人工制作。
3. `song.json` 里的 `blueprint` 字段是留空的——如果后续要接"基于分析写编曲"的环节，
   由 Claude 读 `analysis.json` + MIDI 往 `blueprint` 里写，再驱动 MIDI 生成。

## 遇到问题

- 生成阶段探活失败：本地要先 `./start_api_server_macos.sh` 起 ACE-Step 的 API server；
  云端检查 `base_url`/`api_key`/实例状态。
- madmom 装不上/报错：这是常态，见 `references/install.md`，多半要钉 numpy 版本或单独建环境。
- 某轨扒不出 MIDI：静音/空轨会被跳过并打日志，属正常，不阻断整条链。
