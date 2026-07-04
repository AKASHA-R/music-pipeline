# 生成后端接线

核心思路：本地 ACE-Step 和云端都是 HTTP，链路只认 `GenerationBackend.generate()`。
差别全部收敛到 `config/backends.yaml` 一个文件里，切换 = 改 `default` 一行。

## 配置结构

每个后端一个条目（见 `config/backends.example.yaml`）：

| 字段 | 含义 |
|---|---|
| `type` | 目前只有 `http` |
| `base_url` | 本地 `http://localhost:8001` / 云端你的 endpoint |
| `generate_path` | 生成接口路径 |
| `api_key` | 云端可能需要，本地一般 null |
| `timeout` | 秒。生成慢，给大一点 |
| `field_map` | 把本链路的规范参数 → 该 API 的实际字段名 |
| `extra` | 每次请求都固定带上的参数（如 `config_path`） |
| `response` | 怎么从响应里拿到音频 |

## field_map：唯一需要你对齐的东西

本链路内部只认三个规范参数：`prompt` / `reference` / `duration`。
`field_map` 把它们翻译成目标 API 的字段名。例如 ACE-Step 若把文本描述叫
`caption`、把 cover 源音频叫 `src_audio`，就写：

```yaml
field_map:
  prompt: "caption"
  reference: "src_audio"
  duration: "duration"
```

> 这些字段名是**示例**。第一次接某个 endpoint 时，去看它的 API 文档
> （ACE-Step 本地一般是 `http://localhost:8001/docs`），按实际改。改配置，不改代码。

其余后端特定参数（seed、steps、cfg、lora_path 等）不进 field_map——
它们通过 `generate --param key=value` 或 `--lora` 透传，直接进请求体。

## response：三种取音频的方式

| `mode` | 适用 | 需要的字段 |
|---|---|---|
| `bytes` | 同步返回 wav 字节（本地常见） | 无 |
| `url` | 返回一个音频下载地址 | `audio_field`（点号取嵌套，如 `data.url`） |
| `poll` | 异步：先返回 job_id，再轮询 | `job_field` / `poll_path` / `audio_field` / `poll_interval` |

云端 GPU 服务多是 `poll`（异步任务），本地 API 多是 `bytes` 或 `url`。

## "参考/喂歌"是怎么走的

`generate --reference some.wav` 时，链路把该音频读成 base64，塞进
`field_map.reference` 指定的字段。这对应 ACE-Step 的 cover / repaint /
audio-to-audio——**推理时条件控制，不动模型权重**。若你的 endpoint 收的是
url 而非 base64，在 `http_backend.py` 的 `generate()` 里改这一处，或在
`extra` 里预置一个可访问的 url 字段。

## LoRA（云端训、本地推）

训练不在本链路。云端把 LoRA 训好，下载 `.lora` 文件，然后：

```bash
python -m scripts.pipeline generate --project ./demo --prompt "..." --lora ~/loras/x.lora
```

`--lora` 会作为 `lora_path` 透传进请求体。字段名按你后端的实际约定，
必要时在 `field_map` 或后端侧对齐。

## 加一个全新类型的后端（非 HTTP）

如果以后要接一个进程内的纯本地 Python 后端（不走 HTTP），在
`scripts/backends/__init__.py` 的 `get_backend()` 里按 `type` 分派，
新写一个继承 `GenerationBackend` 的类实现 `generate()` 即可。上层链路无感。
