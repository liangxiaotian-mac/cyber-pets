# Cyber Pets (macOS 本地 AI 桌面宠物)

Cyber Pets 是一个**本地优先**的 AI 桌面宠物项目，目标是打造长期陪伴的可进化数字生命体，而不是一次性聊天工具。

## 当前已实现（MVP Core）

- 情绪引擎：基于权重机制的状态计算（开心/平静/无聊/难过/生气/困/傲娇）
- 人格引擎：按事件驱动人格参数变化，并带每日上限
- 记忆系统：短期对话、长期向量化记忆、Top-K 召回与遗忘衰减
- 数据存储：SQLite schema 初始化 + 对话/人格/情绪快照落库
- 交互入口：本地 CLI 示例（便于先验证核心逻辑）

## 快速开始

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
python -m cyber_pets.cli
```

## 桌面悬浮版（推荐）

新增桌面悬浮宠物窗口（可拖拽、可置顶、可调透明度），并内置聊天输入框：

```bash
./start-desktop
```

或手动运行：

```bash
PYTHONPATH=src python3 -m cyber_pets.desktop
```

### 可选：启用本地大模型回复（Ollama）

现在默认会启用 Ollama。首次运行 `python -m cyber_pets.cli` 时，程序会自动尝试：

- 自动安装 Ollama（macOS + Homebrew）
- 自动启动 Ollama 服务
- 自动拉取模型（默认 `qwen2.5:3b`）

启动过程会输出分阶段日志（`[启动 HH:MM:SS] ...`），模型下载期间会周期性显示“已等待 Ns”进度心跳。

可选参数：

- `CYBER_PETS_OLLAMA_MODEL`（默认 `qwen2.5:3b`）
- `CYBER_PETS_OLLAMA_BASE_URL`（默认 `http://127.0.0.1:11434`）
- `CYBER_PETS_OLLAMA_TIMEOUT`（默认 `30` 秒）
- `CYBER_PETS_AUTO_SETUP_OLLAMA`（默认 `1`，设为 `0` 关闭自动安装）
- `CYBER_PETS_AUTO_PULL_MODEL`（默认 `1`，设为 `0` 关闭自动拉取）

### 语音输出（TTS）

支持 macOS `say` 语音播报，并按情绪自动调节语速（开心快一点、难过慢一点等）。

- `CYBER_PETS_TTS`：是否开启（`1/0`）
- `CYBER_PETS_TTS_PROVIDER`：`say` 或 `edge`（默认脚本为 `edge`，不可用会自动回退 `say`）
- `CYBER_PETS_TTS_RATE`：基础语速（默认 `190`）
- `CYBER_PETS_TTS_VOICE`：可选声音（如 `Tingting`）
- `CYBER_PETS_TTS_VOICE_ZH`：中文优先音色（默认 `Tingting`）
- `CYBER_PETS_TTS_EDGE_VOICE`：edge-tts 音色（默认 `zh-CN-XiaoxiaoNeural`）
- `CYBER_PETS_TTS_INTERRUPT`：新回复是否打断上一次播报（默认 `1`）
- `CYBER_PETS_AUTO_SETUP_EDGE_TTS`：缺少 `edge-tts` 时自动安装（默认 `1`）
- `CYBER_PETS_EDGE_TTS_INSTALL_TIMEOUT`：自动安装超时秒数（默认 `180`）

启动时会显示 TTS 安装进度日志（检测/安装中/成功或失败回退）。

## 系统权限（可选）

默认关闭。开启后，宠物可执行有限系统动作（每次都要二次确认）：

```bash
CYBER_PETS_ENABLE_SYSTEM_ACTIONS=1 PYTHONPATH=src python3 -m cyber_pets.cli
```

支持的自然语言指令示例：

- `帮我在桌面创建文件夹 工作资料`
- `帮我写个word 周报 内容：本周完成了登录模块重构`
- `打开浏览器访问 google`
- `帮我写个日记`
- `改下日记名字，用今天的日期`
- `帮我记个待办：明天 10 点开组会`
- `帮我查一下今天的天气`

## 运行测试

```bash
PYTHONPATH=src python -m unittest discover -s tests
```

## 项目结构

- `docs/architecture.md`：产品与系统架构设计
- `db/schema.sql`：SQLite 数据表
- `src/cyber_pets/`：核心逻辑（emotion/personality/memory/storage/pet）
- `tests/`：核心单元测试

## 下一步计划

1. 接入 Tauri 壳层，实现透明悬浮桌宠窗口
2. 接入 Ollama 与在线 LLM Provider 抽象
3. 引入真实 Embedding 模型（BGE/sentence-transformers）与向量数据库
4. 增加主动行为调度与成长阶段升级任务
