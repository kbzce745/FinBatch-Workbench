# FinBatch Workbench · 金融日终风控调度工作台

面向金融日终批处理（EOD Batch）场景的全栈 DAG 调度评估、异步并发执行与风控规则扫描工作台。

- **后端**：Python + FastAPI + Uvicorn + SQLite（零外部数据库依赖）+ SSE 实时推送
- **前端**：React 19 + TypeScript + Vite + Tailwind CSS（明亮极简现代金融工作台风）

## 项目目录结构

```text
.
├── backend/
│   ├── app/
│   │   ├── api/            # RESTful 路由与 Pydantic Schema
│   │   ├── engine/         # 纯 DAG 环检测、CPM/受限并发排期与异步熔断执行引擎
│   │   ├── services/       # T4 真实风控规则扫描器、SSE 事件总线与业务编排
│   │   ├── storage/        # SQLite Schema、模拟流水生成器与 Repository
│   │   └── main.py         # FastAPI 入口（启动自动初始化数据并支持托管前端产物）
│   ├── data/
│   │   └── samples/        # 内置 Hugging Face PaySim 公开金融数据集 2,000 行离线样本
│   ├── tests/              # pytest 单元测试与 API 集成测试（97% 覆盖率）
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/            # 类型安全 API Client 与金额/耗时格式化
│   │   ├── components/     # HeaderBar / KpiStrip / DagCanvas / GanttTimeline / RiskResultPanel / Drawer
│   │   └── types/          # TypeScript 领域类型定义
│   └── package.json
├── screenshots/            # 前端核心运行截图
├── DESIGN.md               # 架构规划、Mermaid 图表与 AI 协作复盘
└── README.md
```

## 快速本地启动（3 分钟内运行）

### 环境要求

- Python 3.11+（已验证兼容 Python 3.14）
- Node.js 20+ 与 npm

### 1. 启动后端服务（自动初始化 SQLite 模拟数据）

**Windows (PowerShell)：**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

**macOS / Linux：**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> [!NOTE]
> 后端启动时若检测到 `backend/data/finbatch.db` 为空，将自动写入 3,000 条日终模拟交易流水及预置 6 个调度任务（`T1`–`T6`），无需任何手动建库操作。

### 2. 启动前端工作台

**方式 A：开发模式（推荐，前后端热重载分离运行）**

```bash
cd frontend
npm install
npm run dev
```

浏览器访问 `http://localhost:5173`（Vite 已配置 `/api` 代理至 `http://127.0.0.1:8000`）。

**方式 B：构建后单端口访问**

```bash
cd frontend
npm install
npm run build
```

构建生成 `frontend/dist/` 后，重启或直接访问后端地址 `http://127.0.0.1:8000` 即可一屏使用全部功能。

### 3. 运行自动化测试与覆盖率统计

```bash
cd backend
pytest --cov=app --cov-report=term-missing -v
```

共 14 项测试（总语句覆盖率 **97%**），覆盖环检测（含精确环路提取与自环校验）、串/并行耗时与关键路径测算、受限并发（`max_workers`）约束、故障级联熔断（`SKIPPED`）隔离、SSE 事件总线实时/重放、以及 Hugging Face PaySim 公开 CSV 导入与 T4 真实 SQLite 风控扫描集成测试。

## 核心能力演示指南

1. **Dry-Run 预演与并发调节**：在顶部切换「并发上限」为 `1`、`2`、`3`，观察 KPI 串/并行耗时对比、加速比以及下方双轨甘特图时间窗变化；悬停任意 DAG 节点或甘特图行可双向高亮上下游依赖并查看底部 CPM 松弛时间（Slack）。
2. **公开真实数据集 / 本地 CSV 导入**：点击顶部左上角数据池下拉菜单，可一键「载入 PaySim 公开集 (2,000 笔)」（源自 Hugging Face `purulalwani/Synthetic-Financial-Datasets-For-Fraud-Detection` 离线样本）或上传任意本地 `.csv` 文件，T4 预估耗时将实时更新。
3. **循环依赖检测（Cycle Detection）**：点击「拓扑 / 耗时配置」→ 点击「一键注入循环依赖 (T1 依赖 T6)」，工作台将即时弹出 Toast 报错并在 DAG 画布标红完整环路；点击「恢复默认 6 任务」可一键还原。
4. **异步并发执行与 T4 真实风控扫描**：确认「模拟故障：无」，点击「启动执行」，通过 SSE 实时观察 `T1`–`T6` 状态机跃迁与实际/预估耗时对比，完成后右侧面板自动展示 T4 命中的高风险异常交易统计与明细表（支持按规则芯片筛选）。
5. **故障注入与下游熔断**：在顶部或直接点击画布中的 `T2` 节点设为模拟故障源，点击「启动执行」，可验证 `T2` 失败后其直接/间接下游 `T4`、`T6` 立即熔断为 `SKIPPED`，而独立并行分支 `T3`、`T5` 不受影响继续完成。

## 核心 RESTful API 概览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/init` | 重新生成模拟金融流水（1,000–5,000 条）并恢复默认任务 |
| `POST` | `/api/transactions/load-public-sample` | 一键导入内置 Hugging Face PaySim 公开数据集样本（2,000 条） |
| `POST` | `/api/transactions/import` | 导入自定义 CSV 交易流水（自动识别 PaySim 与标准中英文表头） |
| `GET` / `PUT` | `/api/tasks` | 读取（含 T4 动态耗时测算）或保存任务拓扑与耗时 |
| `POST` | `/api/tasks/reset` | 一键恢复默认 6 任务配置 |
| `POST` | `/api/dry-run` | 环检测、串/并行耗时测算、关键路径与甘特排期计算 |
| `POST` | `/api/runs` | 启动异步并发执行（支持 `max_workers` 与 `fail_node_id`） |
| `GET` | `/api/runs/{run_id}` | 获取某次执行的完整状态快照与 T4 风控报表 |
| `GET` | `/api/runs/{run_id}/report` | 导出 T6 归档报表（支持 `?format=csv` / `md` / `json`；T6 未完成返回 409 拦截） |
| `GET` | `/api/runs/{run_id}/events` | SSE 实时事件流（带历史事件重放，防止订阅竞态） |
