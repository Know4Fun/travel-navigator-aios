# Linux + AIOS + 端侧大模型部署指南

本指南说明如何在《中国研究生操作系统开源创新大赛》指定的 **Linux + AIOS + Cerebrum SDK + 端侧大模型（Qwen2.5:7B / Qwen3:8B+4B）** 环境下运行本系统，以及如何与内置的协议兼容轻量 AIOS 内核模式切换。

## 1. 模式一：开箱即用模式（Standalone Embedded AIOS Kernel）

默认 `AIOS_MODE=standalone` 下，系统运行在仓库内置的同协议轻量 AIOS 内核之上，完整实现：
- `AgentScheduler`（`concurrent` / `serial` 调度策略与关键路径优先级）
- `MemoryManager`（版本化分区 **Blackboard** 与选择性局部失效）
- `ToolManager`（白名单工具路由与 `ProvenanceRecord` 来源打标）
- `AccessManager`（按智能体隔离的黑板写入与工具权限控制）

配合阿里云百炼兼容 API（`qwen-plus` / `qwen-turbo`）或本地 Ollama（`qwen2.5:7b` / `qwen3:8b` / `qwen3:4b`）即可直接运行：

```bash
conda env create -f environment.yml
conda activate travel-navigator-aios
cp .env.example .env
# 在 .env 中填入 DASHSCOPE_API_KEY 或 QWEN_API_KEY
uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

## 2. 模式二：连接官方 `agiresearch/AIOS` + `Cerebrum`（Native AIOS）

在 Linux GPU 主机或麒麟操作系统环境（openKylin / Ubuntu）部署官方 AIOS 内核时：

### 步骤 A：部署 Ollama 端侧模型
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3:8b
ollama pull qwen3:4b
# 或赛题标准模型：
ollama pull qwen2.5:7b
```

### 步骤 B：启动官方 `agiresearch/AIOS` Kernel Server
```bash
git clone https://github.com/agiresearch/AIOS.git
cd AIOS
conda create -n aios-kernel python=3.11 -y && conda activate aios-kernel
pip install -r requirements.txt
python -m aios.server --port 8001
```

### 步骤 C：安装 `agiresearch/Cerebrum` SDK 并切换本系统至 Native 模式
```bash
git clone https://github.com/agiresearch/Cerebrum.git
cd Cerebrum && pip install -e .
```

修改 `.env`：
```env
AIOS_MODE=native
AIOS_KERNEL_URL=http://127.0.0.1:8001
AIOS_LLM_PROVIDER=openai
LLM_BASE_URL=http://127.0.0.1:11434/v1
AIOS_COORDINATOR_MODEL=qwen3:8b
AIOS_SPECIALIST_MODEL=qwen3:4b
```

随后启动 Travel Navigator，所有 `llm_chat` 与 `llm_call_tool` 系统调用将经由 [native_adapter.py](../backend/aios_runtime/native_adapter.py) 通过 Cerebrum `send_request` / AIOS HTTP Syscall 路由到外部 `AIOS` 内核调度器执行；当设置 `AIOS_MODE=auto` 且外部 `AIOS_KERNEL_URL` 不可达时，系统会自动回退到内置 Standalone AIOS 内核以保证可用性。
