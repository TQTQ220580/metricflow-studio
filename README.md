# MetricFlow Studio · 业务口径感知的电商智能分析与 A/B 策略 Copilot

承接 1.10 亿条电商点击流沉淀的 16 张 DuckDB 聚合表，解决业务方临时多维取数、异动归因与 A/B 实验中的 **指标口径幻觉、跳过数据质量排查与统计计算误差** 问题。项目集成 **FastAPI + DuckDB 全栈分析工作台**、**Dify 13 节点三分支 Chatflow** 与 **120 题 L1–L4 分层基准评测体系**。

- **[Dify 多分支策略诊断 Copilot（在线体验）](https://udify.app/chat/t3xURzf2ZTXUbmEL)** · [Dify Chatflow DSL](dify/metricflow_chatflow.yml) · [120 题重算报告](data/eval/rescored_report.md)

## 京东搜索诊断案例

基于从京东实际业务采集并公开发布的 JDsearch 研究样本，实测 **173,831 条查询样本、15,510,012 个候选商品槽位**。按匿名词元数观察购买标记查询占比，1 个词元组为 16.11%，5 个及以上组为 9.26%。工作台「AI 问数助手」可直接执行样本对账、词元分组和一级类目三个预置查询。 [数据来源、复现与实测](cases/jdsearch/) · [聚合结果](data/jdsearch/)

## 核心架构

1. **全栈数据策略工作台（`backend/` + `frontend/`）**：
   - 基于 FastAPI + DuckDB + SQLite 打造 9 大核心模块：策略工作台、转化诊断台（含 CSV 上传实时重算）、留存与品类结构、RFM/SHAP 归因与确定性 A/B 统计引擎（样本量测算 / 双侧 Z 检验 / 1:1 卡方 SRM 校验）、任务看板与排期甘特图、报告与方案中心、口径知识库、ChatBI 问数助手及 120 题 AI 评测看板。
2. **业务口径语义层与防幻觉检索（`semantic/` + `agent/`）**：
   - 沉淀 16 张数仓表结构与 7 类核心易错业务口径（有序漏斗 vs 用户购买率、剔除 11/14–17 采集空窗重算、留存过滤 `observable = TRUE` 等），基于 BM25 + 别名加权实现 Top-5 Schema 剪枝、口径 RAG 注入、动态 Few-Shot 与只读 SQL 沙箱自修复。
3. **Dify Chatflow（`dify/metricflow_chatflow.yml`）**：
   - **A/B 统计引擎分支**：意图路由 → 参数提取 → **Python 确定性统计代码节点**（精确计算样本量、Z 值、p-value、95% CI 与 SRM 校验，零大模型心算幻觉）→ 护栏解读。
   - **异动归因分支**：在用户明确询问原因时，根据知识库中对应的证据分析变化，按需要核对采集质量与结构差异。
   - **指标查询分支**：直接回答已有结果与口径。需要取数时，给出只读 SQL 供运行。
   - **澄清分支**：询问需要查的指标、时间段或要解释的变化。
   - **DuckDB SQL 护栏分支**：意图路由 → Schema 检索 → SQL 生成 → **Python 只读沙箱与口径静态护栏**（拦截写操作并扫描高频口径陷阱）。
4. **120 题分层基准评测与 Bad Case 归因（`eval/` + `data/eval/`）**：
   - 覆盖 L1 单表聚合、L2 多表环比、L3 复杂口径陷阱、L4 异动归因 4 个难度层（各 30 题），全量 Gold SQL 经 DuckDB 100% 实测通过。

## 120 题归档 SQL 重算结果（`deepseek-chat`）

| 版本 | 原准确率 | 重算准确率 | L1 单表 | L2 多表环比 | L3 复杂口径 | L4 异动归因 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| V0（基线） | 45.83% | 50.83%（61/120） | 60.0% | 60.0% | 46.7% | 36.7% |
| V1（Schema 剪枝 + 口径 RAG） | 79.17% | 85.83%（103/120） | 96.7% | 93.3% | 90.0% | 63.3% |
| V2（+ 动态 Few-Shot + 自修复） | 82.50% | 90.00%（108/120） | 96.7% | 93.3% | 96.7% | 73.3% |

重算复用 [原始评测](data/eval/summary_report.md) 保存的 SQL、题集与数仓快照，按字段、单位、精度和排序重新判分。V0 的 26 道异常空结果题，V2 有 23 道通过新规则。工作台评测看板展示原始归档数据。

复现重算与回归测试，无需模型 API Key。

```powershell
python -m eval.replay_eval
python -m unittest discover -s tests -v
```

## 快速启动

```powershell
pip install -r requirements.txt

# （可选）配置 DeepSeek API Key 开启大模型实时 Text-to-SQL，不配置默认运行离线语义 + 真实 DuckDB 模式
# $env:DEEPSEEK_API_KEY = "sk-你的Key"

python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

启动后访问：**http://127.0.0.1:8000**
