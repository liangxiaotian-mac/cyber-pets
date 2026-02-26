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
