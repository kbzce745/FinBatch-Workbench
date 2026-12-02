# FinBatch Workbench 架构规划与 AI 协作复盘

## 1. 开发规划与任务拆解

面对 2–3 小时的全栈限时交付，我将研发过程拆解为 4 个严格串行验收的阶段，自底向上推进而非一次性让 AI 生成“大泥球”代码：

1. **需求边界确认与环境探查（15 min）**：通读需求与评分维度，明确技术栈（FastAPI + SQLite + React/TS/Tailwind），补齐本地 Node.js 环境并确立四层目录与 RESTful 契约。
2. **纯算法引擎与数据层先行（45 min）**：先指导 AI 实现零框架耦合的 `engine/`（Kahn + DFS 精确提环、CPM + `max_workers` 列表排期、异步熔断引擎）与 SQLite/CSV 数据层（内置 Hugging Face PaySim 公开数据集离线样本），第一时间用 `pytest` 锁死核心正确性。
3. **服务编排、T4 扫描与前端工作台（65 min）**：接入真实 T4 风控规则引擎与带重放缓冲的 SSE 事件总线；前端对标 Dagster+ 与 Stripe Dashboard 拆分为独立组件实现，补充双向悬停高亮与 CPM 松弛时间指示条。
4. **浏览器全链路验收与覆盖率加固（25 min）**：在 1440×900 视口下真机走查 Dry-Run、环检测、PaySim 导入扫描与故障熔断，结合截图纠偏并补齐 SSE/API 边界测试至 97% 覆盖率。

## 2. 系统架构与模块边界

后端采用严格四层解耦，`backend/app/engine/` 经导入审计 **100% 仅依赖 Python 标准库**，零 FastAPI 与 SQLite 耦合：

- **接口路由层（`backend/app/api/`）**：仅处理 Pydantic 参数校验、异常映射（环检测返回 HTTP 422 及 `cycle_path`）与 SSE 流式响应。
- **DAG 调度算法层（`backend/app/engine/`）**：纯领域模块，封装环检测（`validator.py`）、CPM/受限并发规划（`planner.py`）和异步熔断执行器（`executor.py`），通过回调注入 T4 处理函数与事件监听。
- **业务编排层（`backend/app/services/`）**：协调存储层与调度引擎，包含 T4 真实风控扫描器（`risk_scanner.py`）与支持历史重放的内存 SSE 事件总线（`event_bus.py`，消除创建任务与订阅 SSE 的竞态）。
- **数据存储层（`backend/app/storage/`）**：封装 SQLite 建表、模拟流水生成与 PaySim/标准 CSV 解析导入器（`csv_importer.py`）。

### 前后端数据流转图

```mermaid
flowchart LR
    UI["React + TS 工作台\n(DAG画布 / 双轨甘特图 / 风控表)"]
    API["FastAPI 路由层\n/api/dry-run · /api/runs · /api/transactions/* · SSE"]
    SVC["WorkbenchService\n编排 + RiskScanner + EventBus"]
    ENG["DAG 纯算法引擎\nValidator · Planner · Executor"]
    DB[("SQLite + PaySim CSV\ntransactions / tasks / runs")]

    UI -- "REST 请求 (评估 / 执行 / CSV导入)" --> API
    API -- "SSE 实时状态推送" --> UI
    API --> SVC
    SVC -- "纯领域对象调用" --> ENG
    ENG -- "节点状态事件回调" --> SVC
    SVC -- "读写流水与批次记录" --> DB
```

### 任务节点状态机图

```mermaid
stateDiagram-v2
    [*] --> PENDING : 批次创建
    PENDING --> RUNNING : 全部前置依赖 SUCCESS 且获取到 Worker 槽位
    PENDING --> SKIPPED : 任意直接/间接上游节点 FAILED（即时级联熔断）
    RUNNING --> SUCCESS : 节点正常执行完成（T4 产出风控报表）
    RUNNING --> FAILED : 触发故障注入或执行异常
    SUCCESS --> [*]
    FAILED --> [*]
    SKIPPED --> [*]
```

## 3. 前端设计思路

- **单屏金融终端信息架构**：参考 Dagster+ 与 Stripe Dashboard，采用 1440×900 一屏三区布局——顶部统一控制栏（数据池与 PaySim/CSV 导入、并发上限、故障注入、拓扑配置、主操作按钮）、中部 4 联 KPI 指标条、下部 7:5 分栏（左栏 SVG 拓扑画布 + 双轨甘特图，右栏聚合 T4 风控明细、SSE 事件流与历史批次）。
- **明亮极简视觉与微交互**：采用浅冷灰基底（`#F5F7FA`）+ 纯白卡片（`#FFFFFF`）+ 1px 细边框（`#E2E8F0`），主动去除冗余装饰图标，通过排版层级、极小状态圆点与克制语义色建立清晰视觉秩序；全部耗时与金额采用 `JetBrains Mono` + `tabular-nums` 等宽对齐；支持 DAG 节点与甘特图行双向悬停联动高亮及底部 CPM `Slack`（松弛时间）实时检视。

## 4. 单元测试与覆盖率量化结果

后端通过 `pytest --cov=app --cov-report=term-missing` 实测，**14/14 用例全部通过**（耗时约 `3.1s`），**整体语句覆盖率达 97%**（共 1,146 条语句，未覆盖 33 条）：

| 模块分组 | 核心文件 | 语句数 | 实测覆盖率 | 核心验证点 |
| --- | --- | ---: | ---: | --- |
| DAG 纯调度引擎 | `engine/{models,executor,planner,validator}.py` | 424 | **97.4%** | 环检测与精确提环、自环/缺失依赖、CPM 关键路径漂移、`max_workers` 严格上限、故障级联熔断隔离 |
| 业务与报表编排 | `services/{event_bus,risk_scanner,report_exporter,workbench}.py` | 281 | **99.3%** | SSE 实时订阅与滞后重放（**100%**）、T4 扫描（**100%**）、T6 三格式报表导出与熔断拦截（**100%**） |
| RESTful 接口层 | `api/{routes,schemas}.py`、`main.py` | 180 | **97.8%** | 全接口闭环、HTTP 422 环路报错、409 熔断禁导、404 校验、PaySim 公开集导入与 SSE 流解析 |
| 数据与 CSV 层 | `storage/{db,seed,repository,csv_importer}.py` | 261 | **93.9%** | SQLite 自动初始化、Hugging Face PaySim 2,000 行 CSV 与中英文标准 CSV 解析 |
| **后端总计** | **`app/**`** | **1,146** | **97%** | **14 passed / 0 failed** |

## 5. AI 协作纠偏实录

### 案例 1：T4 风控规则阈值失真导致误报率偏高

- **问题定位**：首轮验收时，T4 对 3,000 笔模拟流水检出 429 笔异常（检出率 14.3%），偏离真实金融风控的尾部异常分布。排查发现 AI 在 `risk_scanner.py` 中将规则 R3（高频拆分疑似洗钱）按全量交易笔数 `>= 8` 统计，而 180 个账户人均交易 16.6 笔，造成大量正常买卖误报。
- **修复与验证**：将 R3 聚合维度精准收敛至「转账」类型并提高金额阈值（单账户转账 `>= 8` 笔且累计 `>= 250 万`），复测后合成数据检出率回归至 3.8%–4.9%，真实 PaySim 2,000 行公开样本检出率为 `1.45%`（29 笔）。

### 案例 2：明亮极简重构后的排版折行、标题截断与 Toast 遮挡

- **问题定位**：通过 1440×900 浏览器截图逐区复检，发现 3 处细节瑕疵：（1）右侧风控表窄列导致 `类型`/`风险` 徽章折行；（2）`T4` 节点内联「动态」标签与 9 字中文标题同行导致截断为 `高风险交易规...`；（3）早期右上角 Toast 会短时遮挡第 4 张 KPI 卡片。
- **修复与验证**：为表格列补充 `whitespace-nowrap`、将「动态」徽章上移至节点顶栏、并将 Toast 移至右下角，经二轮浏览器截图确认全屏零折行、零截断、零遮挡。
