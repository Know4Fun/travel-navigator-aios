# Travel Navigator (AIOS) — 基于 AIOS 共享黑板与神经符号机制的多智能体旅游规划系统

<p align="center">
  <strong>第二届中国研究生操作系统开源创新大赛《智能体操作系统中的多智能体协作技术》复现与增强工程实现</strong>
</p>

<p align="center">
  <img src="docs/screenshots/02-split-route-document.png" alt="Travel Navigator 三栏工作台实机截图" width="900" />
</p>

---

## 项目简介

**Travel Navigator (AIOS)** 围绕赛题《智能体操作系统中的多智能体协作技术》设计并实现，针对传统单一大模型“缺乏专业分工、串行耗时过长、预算与路线易幻觉、修改需求需全链路重跑”四大痛点，结合 2025–2026 年多智能体协作（MAS）前沿研究，构建了一套运行于 **AIOS 内核抽象层之上的「共享黑板（Blackboard）+ 神经符号混合求解（Neuro-Symbolic）」多智能体旅行决策系统**。

### 核心亮点与学术依据

1. **AIOS 共享黑板与操作系统语义深度映射**（借鉴 *AIOS*, `arXiv:2403.16971`；*Blackboard MAS*, `arXiv:2510.01285`）
   - **`MemoryManager`（共享黑板）**：采用版本化分区共享内存（`constraints`、`attractions`、`dining`、`stays`、`transport`、`solved_plan`、`conflict_tickets`、`critic_verdict`、`itinerary`），消除传统中心统筹者（Supervisor）的上下文吞吐瓶颈。
   - **`AgentScheduler`（并发/串行双策略调度器）**：原生支持 `concurrent`（关键路径优先级 + 异步并发）与 `serial`（单通道顺序基线）双模式无缝切换，直观验证 AIOS 并发提速。
   - **`AccessManager`（权限隔离）**：按 Agent 严格限定黑板写入分区与 `ToolManager` 工具白名单，防止越权污染。
   - **双模 AIOS 适配（`AIOSRuntime`）**：兼容官方 `agiresearch/AIOS` + `Cerebrum` 系统调用协议（`send_request` / `llm_chat` / `llm_call_tool`），支持 `standalone` 开箱即用模式与 `native` 外部 AIOS Server 模式（部署细节见 [docs/aios-deployment.md](docs/aios-deployment.md)）。
2. **神经符号混合求解（Neuro-Symbolic）杜绝硬约束幻觉**（借鉴 *TravelAgent*, `arXiv:2409.08069`；*ChinaTravel*, ICLR 2026）
   - 第一层 4 个并发 **`ScoutAgent`**（`AttractionScout`、`FoodScout`、`StayScout`、`TransportScout`）调用真实工具检索并写入**多档位 `CandidatePool`**。
   - **`SymbolicPlanSolver`** 以 **零 Token 确定性算法** 在候选池上求解硬约束：**预算上限 CSP**、**地理聚类 + 2-opt 去回头路优化**、**无重叠每日时间窗排程**；若无解则在黑板投递 **`ConflictTicket`** 精准唤醒瓶颈代理局部重采样。
   - **`ExperienceCritic`** 独立审阅软约束与工具溯源完整度，最多 **5 轮协商封顶**，超限自动停止返工并以 **`UnverifiedNotice`** 降级交付，彻底消除死循环风险。
3. **多轮追问局部失效与缓存复用**
   - 当用户在会话内提出增量修改（如 `"餐饮全部改为素食"`）时，`IntentParserAgent` 仅失效受影响黑板分区（`dining`），其余未受影响分区（`stays`、`transport` 等）直接命中 **`Cached 0ms`** 复用。
4. **零额外 Key 分级真实工具链 + 溯源打标（`ProvenanceRecord`）**
   - **`web_search`**：阿里云百炼原生联网搜索（`enable_search` + `enable_source`） → 可选 Tavily → 内置知识库。
   - **`get_weather`**：高德天气（如配置 `AMAP_API_KEY`） → 免费免 Key **Open-Meteo** 实时预报 → 季节气候兜底。
   - **`search_poi` / `plan_route`**：高德 Web Service v3 → 免费免 Key **OSM Nominatim + OSRM** 真实坐标与路径 → 精选城市 GeoDB 兜底。

---

## 赛题硬指标对齐情况

| 赛题核心要求 | 本系统实现情况 | 核验状态 |
| :--- | :--- | :--- |
| **基于 AIOS-Agent SDK 设计** | `AIOSRuntime` 实现 Cerebrum 兼容系统调用契约与 `Native / Standalone` 双模内核 | ✅ 已通过单元测试 |
| **≥ 4 种可协作智能体** | 7 类专职角色：`IntentParserAgent`、4 个领域 `ScoutAgent`、`SymbolicPlanSolver`、`ExperienceCritic`、`ItineraryNarrator` | ✅ 已核验 |
| **≥ 4 个可并行子任务** | 第一层 4 个无依赖领域检索代理（景点、餐饮、住宿、交通）并行执行 | ✅ 已核验（Gantt 实测重叠并发） |
| **≥ 3 对双向交互** | 基于黑板 `ConflictTicket` 构建多对多双向协商（`IntentParser ↔ Scouts`、`SymbolicPlanSolver ↔ Stay/Transport/FoodScout`、`ExperienceCritic ↔ AttractionScout` 等） | ✅ 已核验 |
| **先后顺序与依赖关系约束** | `ConstraintSpec` → 4 并发 `CandidatePool` → `SymbolicPlanSolver` → `ExperienceCritic` → `ItineraryNarrator`，支持局部重规划 | ✅ 已核验 |
| **并发较串行总耗时减少 ≥ 20%** | 百炼真实 API 同任务实测：串行 **69.25s** → 并发 **41.16s**，耗时减少 **40.6%**（**1.68x** 提速） | ✅ 实测通过 |

---

## 系统架构

```mermaid
flowchart TD
    U["用户（Web 语音与文字工作台 / B端 REST & SSE API）"] --> API["FastAPI 网关 + SSE + SQLite"]
    API --> IP["IntentParserAgent · qwen-plus"]

    subgraph KERNEL["AIOS 内核层（Native Cerebrum 适配器 / Embedded Standalone Kernel）"]
        SCH["AgentScheduler（Concurrent / Serial 双模式调度）"]
        BB["Blackboard（MemoryManager 版本化共享内存分区）"]
        TM["ToolManager（分级工具路由 + Provenance 溯源）"]
        AM["AccessManager（分区读写与工具白名单 ACL）"]
    end

    IP -->|"ConstraintSpec & 分区失效 Diff"| BB
    BB -->|"并发唤醒"| SCH

    subgraph SCOUTS["Layer 1: 4 并发 ScoutAgent · qwen-flash"]
        AS["AttractionScout"]
        FS["FoodScout"]
        SS["StayScout"]
        TS["TransportScout"]
    end

    SCH --> AS & FS & SS & TS
    AS & FS & SS & TS <-->|"llm_call_tool"| TM
    TM <--> EXT["DashScope 联网搜索 / Open-Meteo 天气 / AMap -> OSM+OSRM -> 精选兜底库"]
    AS & FS & SS & TS -->|"多档位 CandidateItems + Provenance"| BB

    BB --> SOL["SymbolicPlanSolver（零 Token 预算 CSP + 2-opt 动线 + 时间窗）"]
    SOL -->|"硬约束冲突: Hard ConflictTicket"| BB
    SOL -->|"SolvedPlan + BudgetLedger"| CRIT["ExperienceCritic · qwen-plus"]
    CRIT -->|"软约束建议: Soft ConflictTicket (<= 5 轮)"| BB
    BB -.->|"仅唤醒瓶颈 Scout 局部重采样，其余 Cached"| SCH
    CRIT -->|"通过或达上限附带 UnverifiedNotice 降级"| NAR["ItineraryNarrator · qwen-plus"]
    NAR --> API
```


景点排程会校验明确的开放时段；已知时段与排程冲突、营业时间缺失或包含未解析例外时，求解器会定向请求 AttractionScout 重检，且不把该行程标记为可行。协商轮次耗尽后，系统会以未核实提示展示未闭环项。

---

## 实测性能基准与界面截图

### 1. 阿里云百炼真实 API 串行 vs 并发基准对比

运行命令：
```bash
python scripts/run_benchmark.py --mode live \
  --prompt "我们两个人想去大同和北京玩5天4晚，从上海出发，总预算7500元，喜欢历史古迹和拍照，不吃太辣"
```

实测结果（`dashscope`，`qwen-plus` + `qwen-flash` + 实时 `Open-Meteo` / `OSM` / `OSRM` / `DashScope Search`）：

| 指标 | AIOS 串行模式（Serial） | AIOS 并发模式（Concurrent） | 提升幅度 |
| :--- | ---: | ---: | ---: |
| **第一层 4 Scout 检索阶段** | `50.26 s` (`9.13 + 10.01 + 19.81 + 11.30`) | `19.43 s`（4 路并发，取决于最慢分支） | **↓ 61.3%** |
| **SymbolicPlanSolver 求解** | `0.78 ms` | `1.91 ms` | 零 Token 确定性求解 |
| **端到端总耗时** | **`69.25 s`** (`69,249.23 ms`) | **`41.16 s`** (`41,161.16 ms`) | **↓ 40.6%（1.68x 提速）** |

### 2. 界面实机效果

| 极简暖米白欢迎页（语音/文字双入口 + 结构化筛选胶囊） | 对话内嵌路线地图概览 + 右侧每日详细行程表与预算审计 |
| :---: | :---: |
| ![欢迎画布](docs/screenshots/01-welcome-canvas.png) | ![分屏文档与路线概览](docs/screenshots/02-split-route-document.png) |

| 按天缩放的 2-opt 优化互动路线地图（Leaflet） | 多轮追问触发 3 分区 `Cached 0ms` 与 AIOS 调度监控 |
| :---: | :---: |
| ![互动路线地图](docs/screenshots/03-interactive-map.png) | ![AIOS 黑板监控](docs/screenshots/04-aios-telemetry-cached.png) |

---

## 快速开始（独立 Conda 环境）

### 1. 创建专属 Conda 环境并安装依赖

```bash
git clone https://github.com/Know4Fun/travel-navigator-aios.git
cd travel-navigator-aios

# 方式一：使用 environment.yml 一键创建 travel-navigator-aios (Python 3.11)
conda env create -f environment.yml
conda activate travel-navigator-aios

# 或运行脚本一键初始化 Python 环境与前端构建：
# bash scripts/setup_conda.sh
```

### 2. 配置环境变量

```bash
cp .env.example .env
# 在 .env 中填入你的阿里云百炼密钥 DASHSCOPE_API_KEY（或环境变量 QWEN_API_KEY）
# 若未配置 API Key，也可设置 AIOS_LLM_PROVIDER=mock 离线体验全部流程
```

### 3. 构建前端并单端口启动

```bash
cd frontend && npm install && npm run build && cd ..
uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

浏览器访问 `http://127.0.0.1:8000` 即可体验完整三栏工作台；接口文档位于 `http://127.0.0.1:8000/docs`。

---

## 测试与基准复现

```bash
# 运行全部 13 项离线单元与集成测试（覆盖黑板 ACL、选择性缓存失效、符号求解、调度提速与 SSE 接口）
pytest -v tests/

# 运行离线模拟串并行基准对照
python scripts/run_benchmark.py --mode mock

# 运行百炼真实 API 串并行基准对照（需配置 DASHSCOPE_API_KEY / QWEN_API_KEY）
python scripts/run_benchmark.py --mode live
```

---

## 仓库工程文档

- 领域统一词汇表：[GLOSSARY.md](GLOSSARY.md)
- 架构决策记录（ADRs）：[docs/adr/](docs/adr/)
  - [ADR-0001：融合收敛守护机制的 AIOS 基线](docs/adr/0001-aios-baseline-with-convergence-guards.md)
  - [ADR-0002：Native / Standalone 双模 AIOS 运行时适配器](docs/adr/0002-dual-mode-aios-runtime.md)
  - [ADR-0004：零额外 Key 分级工具路由](docs/adr/0004-tiered-zero-key-tool-routing.md)
  - [ADR-0005：AIOS 共享黑板 + 神经符号混合多智能体架构](docs/adr/0005-blackboard-neuro-symbolic-mas.md)
- Linux + 官方 AIOS + Ollama 端侧模型部署指南：[docs/aios-deployment.md](docs/aios-deployment.md)

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
