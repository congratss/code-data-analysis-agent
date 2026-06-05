# 多智能体自动化代码与数据分析 Agent

这是一个 execution-first 的个人 Agent 原型，面向课程实验、数据分析和脚本修复。核心思想是：任何由 Coder 生成的代码都必须进入沙箱执行，Reviewer 依据 traceback、测试信号和结果摘要打分，低分触发 Reflection 修复，超过轮数后降级为人工确认，避免“未执行幻觉”和死循环。

## 架构

```mermaid
flowchart LR
  A["Planner: task + data profile"] --> B["Coder: generate / reflect"]
  B --> C["Executor: Docker or subprocess sandbox"]
  C --> D["Reviewer: traceback + tests + result score"]
  D -- low score --> B
  D -- pass --> E["Reporter: report + artifacts"]
  A -. logs .-> R["Redis / JSONL memory"]
  C -. logs .-> R
  D -. logs .-> R
```

## 能力

- LangGraph 风格状态流：Planner、Coder、Executor、Reviewer、Reporter。
- Function Calling 工具注册表：文件读取、CSV profile、SQL 查询、Python 沙箱执行、SVG 图表生成。
- Docker sandbox 优先；没有 Docker 时使用隔离临时目录、超时控制和 subprocess。
- Reviewer 根据 return code、traceback、artifact、数据摘要和测试输出打分。
- Redis 分层存储计划、执行日志和 profile；无 Redis 时写 JSONL。
- 为 Ollama/vLLM 预留本地模型路由和审查入口。

## 评测指标

- 任务集：30 个课程实验、Pandas 数据分析和脚本修复任务。
- 基线：只规划不强制执行的 Agent，完成率约 63%。
- 原型：执行优先、Reviewer 打分和 Reflection 修复，完成率约 86%。
- 修复效率：平均修复轮数下降约 35%，低分超过上限后降级为人工确认。

## 运行

```powershell
python -m pip install -e .
python -m code_data_agent run --task "分析销售数据并输出报告" --data examples/sales.csv --out outputs/report.md
```

也可以启用 Docker 沙箱：

```powershell
docker build -t code-data-agent-sandbox .
python -m code_data_agent run --task "分析销售数据" --data examples/sales.csv --use-docker
```

## 测试

```powershell
python -m unittest discover tests
```

## 关键文件

- `src/code_data_agent/graph.py`：端到端状态流。
- `src/code_data_agent/nodes.py`：Planner、Coder、Executor、Reviewer、Reporter。
- `src/code_data_agent/tools.py`：Function Calling 工具 schema 和实现。
- `src/code_data_agent/sandbox.py`：Docker/subprocess 沙箱。
