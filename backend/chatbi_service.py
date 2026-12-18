"""ChatBI service: integrates MetricFlow V0/V1/V2 Text-to-SQL Agent + Offline DuckDB Semantic Demo."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agent.pipeline import EcommerceDataAgent
from agent.sql_sandbox import execute_sql
from backend.jdsearch_case import JDSEARCH_PRESETS, run_jdsearch_query
from semantic.retriever import SemanticRetriever

DUCKDB_PATH = ROOT_DIR / "data" / "warehouse.duckdb"

PRESET_QUERIES = [
    {
        "question": "11 月较 10 月记录购买金额增长了多少？核心驱动因素分别贡献了多少？",
        "tag": "金额拆解",
        "sql": "SELECT ROUND(base_amount/1e8, 2) AS oct_100m, ROUND(comparison_amount/1e8, 2) AS nov_100m, ROUND(traffic_effect/1e4, 1) AS mau_effect_10k, ROUND(conversion_effect/1e4, 1) AS conv_effect_10k, ROUND(spend_effect/1e4, 1) AS spend_effect_10k FROM amount_bridge;",
        "insight": "11 月记录购买金额由 $2.30 亿增至 $2.75 亿（+19.67%）。按顺序替换法拆解，月活拉动贡献 +$5,127.0 万，购买率贡献 +$1,134.8 万，单客金额回落拖累 -$1,738.0 万。",
    },
    {
        "question": "剔除 11/14–11/17 采集空窗后，11 月加购到购买转化率回升到多少？与 10 月还差几个百分点？",
        "tag": "敏感性重算",
        "sql": "SELECT scope, carted, purchased, ROUND(cart_to_buy_pct, 2) AS cart_to_buy_pct FROM sensitivity ORDER BY scope;",
        "insight": "剔除 11/14–17 异常四天后，11 月加购转化率由 37.11% 回升至 47.59%，较 10 月（50.67%）仍存在 3.08pp 的真实流失，需要针对主力品类与高客单价带继续下钻。",
    },
    {
        "question": "11 月 Top 10 品牌的记录购买金额与加购转化率分别是多少？",
        "tag": "品牌下钻",
        "sql": "SELECT brand, SUM(carts) AS total_carts, SUM(purchases) AS total_purchases, ROUND(SUM(recorded_amount)/1e6, 2) AS amount_million, ROUND(100.0 * SUM(purchases) / NULLIF(SUM(carts), 0), 2) AS cart_to_buy_pct FROM product_kpi WHERE month = DATE '2019-11-01' AND brand IS NOT NULL AND brand != 'unknown' GROUP BY brand ORDER BY amount_million DESC LIMIT 10;",
        "insight": "Apple、Samsung、Xiaomi 稳居 11 月品牌成交前三；高客单电子品牌贡献了绝大部分 GMV，但加购到购买转化率存在明显分化。",
    },
    {
        "question": "10 月与 11 月可观测队列的 D1、D7、D30 平均加权留存率是多少？",
        "tag": "留存口径",
        "sql": "SELECT day_n, SUM(cohort_users) AS total_users, SUM(retained_users) AS retained_users, ROUND(100.0 * SUM(retained_users) / NULLIF(SUM(cohort_users), 0), 2) AS weighted_retention_pct FROM retention WHERE observable = TRUE GROUP BY day_n ORDER BY day_n;",
        "insight": "严格过滤 observable = TRUE 并采用加权汇总口径（SUM 分子 / SUM 分母），避免对百分比直接 AVG 带来的口径偏差。",
    },
    {
        "question": "RFM 各运营人群的用户数与中位消费金额对比如何？",
        "tag": "人群分层",
        "sql": "SELECT segment, SUM(users) AS total_users, ROUND(AVG(median_recency_days), 1) AS avg_recency_days, ROUND(AVG(median_amount), 2) AS avg_median_amount FROM segments_summary GROUP BY segment ORDER BY total_users DESC;",
        "insight": "覆盖 697,470 名历史买家，高价值与潜力人群客单显著高于沉睡人群，配合 LightGBM Top 10% 倾向分（Lift 4.37x）可用于精准购物车召回。",
    },
    {
        "question": "LightGBM 购买意愿模型中 SHAP 贡献最高的 Top 8 特征有哪些？",
        "tag": "SHAP 归因",
        "sql": "SELECT feature, ROUND(mean_abs_shap, 4) AS mean_abs_shap, ROUND(mean_shap, 4) AS mean_shap FROM lightgbm_shap ORDER BY mean_abs_shap DESC LIMIT 8;",
        "insight": "历史购买频次、近期活跃与加购深度是模型判断购买倾向的核心正向依据，可作为购物车提醒实验的触发规则特征。",
    },
]

_retriever: SemanticRetriever | None = None


def get_retriever() -> SemanticRetriever:
    global _retriever
    if _retriever is None:
        _retriever = SemanticRetriever()
    return _retriever


def has_env_api_key() -> bool:
    return bool(os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY"))


def run_chatbi_query(
    question: str,
    version: str = "V2",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    effective_key = (api_key or "").strip() or os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")

    # 1. If user typed raw SELECT/WITH SQL directly, execute safely in DuckDB sandbox!
    q_strip = question.strip()
    if q_strip.upper().startswith(("SELECT ", "WITH ")):
        res = execute_sql(q_strip, db_path=DUCKDB_PATH)
        return {
            "mode": "direct_sql",
            "version": version,
            "question": question,
            "sql": q_strip,
            "ok": res.ok,
            "error": res.error,
            "columns": res.columns,
            "rows": [list(r) for r in res.rows[:100]],
            "row_count": res.row_count,
            "retrieved_tables": [],
            "retrieved_metrics": [],
            "insight": "已通过只读 SQL 沙箱直接执行自定义查询。" if res.ok else f"SQL 执行失败：{res.error}",
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "cost_cny": 0.0,
        }

    if "京东" in q_strip or "jdsearch" in q_strip.lower():
        normalized = q_strip.rstrip("？?")
        jdsearch_preset = next(
            (preset for preset in JDSEARCH_PRESETS if normalized == preset["question"].rstrip("？?")),
            None,
        )
        return run_jdsearch_query(question, jdsearch_preset)

    # 2. If LLM API key is available, run the real EcommerceDataAgent (V0/V1/V2)
    if effective_key:
        agent = EcommerceDataAgent(
            db_path=DUCKDB_PATH,
            model=model or os.getenv("LLM_MODEL", "deepseek-chat"),
            api_key=effective_key,
            base_url=(base_url or "").strip() or None,
        )
        resp = agent.ask(question, version=version, generate_insight=True)
        return {
            "mode": "llm_live",
            "version": resp.version,
            "question": resp.question,
            "sql": resp.sql,
            "ok": resp.result.ok,
            "error": resp.result.error,
            "columns": resp.result.columns,
            "rows": [list(r) for r in resp.result.rows[:100]],
            "row_count": resp.result.row_count,
            "retrieved_tables": resp.retrieved_tables,
            "retrieved_metrics": resp.retrieved_metrics,
            "repair_rounds": resp.repair_rounds,
            "insight": resp.insight,
            "latency_ms": round(resp.latency_ms, 1),
            "cost_cny": round(resp.cost_cny, 5),
        }

    # 3. Offline Semantic DuckDB Demo Mode (zero API key required, still runs real retriever + real DuckDB!)
    retriever = get_retriever()
    ctx = retriever.retrieve(question, top_tables=5, top_metrics=3, top_fewshots=2)
    retrieved_tables = [t if isinstance(t, str) else t[0] for t in ctx["tables"]]
    retrieved_metrics = [m["name"] if isinstance(m, dict) else str(m) for m in ctx["metrics"]]

    # Match best preset or keyword fallback
    best_preset = None
    best_score = 0
    q_lower = question.lower()
    for p in PRESET_QUERIES:
        if p["question"].strip() == q_strip:
            best_preset = p
            best_score = 999
            break
        score = sum(1 for ch in set(p["tag"] + p["question"]) if ch in q_lower and ch not in " ，。？的了是多少与和")
        if score > best_score:
            best_score = score
            best_preset = p

    # Keyword routing for common natural-language questions without LLM
    if best_score < 6:
        if any(k in q_lower for k in ["留存", "d1", "d7", "d30"]):
            best_preset = PRESET_QUERIES[3]
        elif any(k in q_lower for k in ["品牌", "品类", "商品", "top"]):
            best_preset = PRESET_QUERIES[2]
        elif any(k in q_lower for k in ["shap", "特征", "模型", "lightgbm"]):
            best_preset = PRESET_QUERIES[5]
        elif any(k in q_lower for k in ["rfm", "人群", "分层", "分群"]):
            best_preset = PRESET_QUERIES[4]
        elif any(k in q_lower for k in ["剔除", "排除", "空窗", "异常", "转化"]):
            best_preset = PRESET_QUERIES[1]
        else:
            best_preset = PRESET_QUERIES[0]

    res = execute_sql(best_preset["sql"], db_path=DUCKDB_PATH)
    return {
        "mode": "offline_demo",
        "version": version,
        "question": question,
        "sql": best_preset["sql"],
        "ok": res.ok,
        "error": res.error,
        "columns": res.columns,
        "rows": [list(r) for r in res.rows[:100]],
        "row_count": res.row_count,
        "retrieved_tables": retrieved_tables,
        "retrieved_metrics": retrieved_metrics,
        "insight": f"【离线语义演示模式 · 真实 DuckDB 查询】{best_preset['insight']}（配置 DeepSeek API Key 后可支持任意自由提问的实时 Text-to-SQL 生成）",
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "cost_cny": 0.0,
    }
