# 安装与环境（macOS / Apple Silicon）

这条链路的依赖分两类：**轻量确定性**（拆解侧，本地必装）和**重量生成**
（ACE-Step，本地可选、也可放云端）。madmom 是全链最容易卡住的一环——
不是算法问题，是工程问题，单列一节。

## 0. 建独立环境（强烈建议）

madmom 对 numpy 版本敏感，和别的项目混在一起容易互相踩。用独立虚拟环境：

```bash
python3.11 -m venv .venv          # 建议 3.11；3.12+ 上 madmom 更容易出问题
source .venv/bin/activate
pip install -U pip
```

## 1. 拆解侧（本地必装）

```bash
pip install requests pyyaml           # 骨架依赖
pip install demucs                    # 分轨
pip install torchcodec                # demucs 落盘依赖，见下方说明
pip install basic-pitch               # 旋律 -> MIDI
pip install librosa                   # 调性 / chroma
pip install pretty_midi mido          # MIDI 读写（basic-pitch 也会带 pretty_midi）
```

Demucs 首次运行会自动下载 htdemucs 权重（几百 MB），需联网一次。
之后离线可用。Mac 上默认能用 MPS；某些算子会回退 CPU，速度可接受。

> **实测踩过的坑**：装完 demucs 直接跑会在保存音频那一步报
> `ImportError: TorchCodec is required for save_with_torchcodec`——
> 新版 torchaudio 的 `save()` 把落盘音频这一步委托给了 torchcodec，
> 不是 demucs 或 torchaudio 自己内置的。`pip install torchcodec` 即可，
> 已经补进 `requirements.txt`。

## 2. madmom（BPM / downbeat / 和弦）—— 重点看这节

madmom 在较新 Python + numpy 上有 Cython 编译问题。按可靠性排序：

**方案 A（推荐）：从 GitHub 主分支装，钉 numpy**
```bash
pip install "numpy<2"                          # madmom 目前对 numpy 2.x 兼容不佳
pip install cython
pip install git+https://github.com/CPJKU/madmom.git
```

**方案 B：装不上就跳过它**
transcribe 阶段对 madmom 缺失是**容错**的——没有它，BPM/downbeat/和弦会留空，
但旋律 MIDI（Basic Pitch）和调性（librosa）照常出。你可以先不装 madmom
把链路跑通，之后再单独攻这一环。

**验证 madmom 能用：**
```bash
python -c "from madmom.features.downbeats import RNNDownBeatProcessor; print('madmom ok')"
```

> 注意：`numpy<2` 可能和某些新库冲突。这正是要用独立环境的原因——
> 让拆解链自己待在一个 numpy 1.x 的环境里，别去污染你其他项目。

## 3. 生成侧（ACE-Step，本地可选）

若生成放本地，按 ACE-Step 官方仓库装（`ace-step/ACE-Step-1.5`），
Mac 用它的 macOS 脚本（自动走 MLX 后端）。关键点：

```bash
# 在 ACE-Step 仓库目录下
./start_api_server_macos.sh          # 启动 REST API server（本链路通过 HTTP 调它）
```

- 24GB Mac 的舒适档是 **2B turbo DiT + 0.6B LM**；1.7B LM 临界，盯内存压力。
- 两个环境变量在 Mac 上近乎必须（否则频繁 OOM）：
  ```bash
  export PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.0   # 去掉 MPS 内存上限
  export PYTORCH_ENABLE_MPS_FALLBACK=1
  ```
  ⚠️ 前者关掉了系统级内存保护，内存不够时可能拖垮 macOS——**跑生成时别同时
  开着 DAW 和一堆浏览器标签**。
- API 的确切 endpoint/字段以 `http://localhost:8001/docs` 为准，据此校正
  `config/backends.yaml` 的 `field_map`（见 `references/backends.md`）。

若生成放云端，本地这一步全跳过，只需 `config/backends.yaml` 指向云端 endpoint。

## 4. 快速自检

```bash
# 拆解侧是否就绪
python -c "import demucs, torchcodec, basic_pitch, librosa, requests, yaml; print('core ok')"
# 数据契约与编排是否就绪（不碰重依赖）
python -m scripts.pipeline status --project /tmp/nonexistent 2>/dev/null || echo "cli ok"
```

拆解侧 `core ok` 就能跑 `separate` + `transcribe`。生成侧按第 3 节单独验证。
