# song-pipeline

端到端"生成歌曲 → 拆成 stems 音频谱 + MIDI"的本地 Claude Code skill。
生成后端可插拔（本地 ACE-Step / 云端同构，改配置即切）；拆解全本地。

## 快速开始
1. 读 `references/install.md` 装环境（注意 madmom 那节的坑）
2. `cp config/backends.example.yaml config/backends.yaml`，按你的 endpoint 填
3. 跑：
   ```bash
   python -m scripts.pipeline run-all --project ./demo \
     --prompt "moody city-pop, 90 bpm, female vocal, rhodes, slap bass"
   ```

细节见 `SKILL.md`。挂进 Claude Code 后，相关意图会自动触发本 skill。
