"""Run V0 / V1 / V2 ablation benchmark evaluation with result-set matching & Bad Case taxonomy."""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.pipeline import EcommerceDataAgent
from agent.sql_sandbox import DEFAULT_DB, QueryResult, execute_sql
from eval.scoring import compare_results, load_contracts

BENCHMARK_PATH = ROOT / "eval" / "benchmark_120.json"
RESULTS_DIR = ROOT / "eval" / "results"


def classify_bad_case(item: dict, pred_sql: str, pred_ok: bool, pred_error: str | None, pred_row_count: int, gold_row_count: int) -> str:
    if not pred_ok:
        err = (pred_error or "").lower()
        if any(k in err for k in ("does not exist", "referenced column", "catalog error", "binder error", "no such")):
            return "schema_hallucination"
        return "syntax_or_runtime_error"
    if pred_row_count == 0 and gold_row_count > 0:
        return "empty_result_filter_error"
    sql_low = pred_sql.lower()
    if item["tier"] == "L3_metric_pitfall":
        if "retention" in item["expected_tables"] and "observable" not in sql_low:
            return "metric_definition_error"
        if "avg(" in sql_low and any(t in item["expected_tables"] for t in ("daily_cart_funnel", "retention")):
            return "metric_definition_error"
        return "metric_definition_error"
    if pred_row_count != gold_row_count:
        return "filter_or_grain_mismatch"
    return "aggregation_or_value_mismatch"


def result_bad_case(question: dict, prediction: QueryResult, gold: QueryResult, mismatch: str | None) -> str | None:
    if mismatch is None or mismatch in {"column_contract_mismatch", "ordered_result_mismatch"}:
        return mismatch
    return classify_bad_case(
        question, prediction.sql, prediction.ok, prediction.error, prediction.row_count, gold.row_count
    )


def summarize_records(records: list[dict]) -> dict:
    n = len(records)
    tier_stats: dict[str, list[bool]] = defaultdict(list)
    for record in records:
        tier_stats[record["tier"]].append(record["exact_match"])

    return {
        "n_questions": n,
        "exec_success_pct": round(100.0 * sum(row["exec_ok"] for row in records) / n, 2),
        "exec_accuracy_pct": round(100.0 * sum(row["exact_match"] for row in records) / n, 2),
        "avg_latency_ms": round(sum(row["latency_ms"] for row in records) / n, 1),
        "avg_prompt_tokens": round(sum(row["prompt_tokens"] for row in records) / n, 1),
        "total_cost_cny": round(sum(row["cost_cny"] for row in records), 4),
        "repaired_success_count": sum(row["repair_rounds"] > 0 and row["exact_match"] for row in records),
        "tier_accuracy_pct": {
            tier: round(100.0 * sum(matches) / len(matches), 2)
            for tier, matches in sorted(tier_stats.items())
        },
        "bad_cases": dict(Counter(row["bad_case"] for row in records if row["bad_case"])),
    }


def run_evaluation(versions: list[str], limit: int | None = None, model: str | None = None) -> dict:
    questions = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    if limit:
        # Stratified sample across the 4 tiers
        per_tier = max(1, limit // 4)
        by_tier: dict[str, list[dict]] = defaultdict(list)
        for q in questions:
            by_tier[q["tier"]].append(q)
        sampled = []
        for tier in sorted(by_tier):
            sampled.extend(by_tier[tier][:per_tier])
        questions = sampled[:limit]

    agent = EcommerceDataAgent(db_path=DEFAULT_DB, model=model)
    contracts = load_contracts()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # Pre-execute gold SQLs once
    gold_cache = {}
    for q in questions:
        gres = execute_sql(q["gold_sql"], db_path=DEFAULT_DB)
        assert gres.ok, f"Gold SQL failed for {q['id']}: {gres.error}"
        gold_cache[q["id"]] = gres

    all_records: dict[str, list[dict]] = {}
    summary: dict[str, dict] = {}

    for ver in versions:
        print(f"\n=== Running {ver} on {len(questions)} questions (model={agent.model}) ===")
        records = []

        for idx, q in enumerate(questions, 1):
            try:
                resp = agent.ask(q["question"], version=ver, with_insight=False)
                gres = gold_cache[q["id"]]
                exec_ok = resp.result.ok
                mismatch = compare_results(resp.result, gres, contracts.get(q["id"]))
                bc = result_bad_case(q, resp.result, gres, mismatch)
                rec = {
                    "id": q["id"],
                    "tier": q["tier"],
                    "topic": q["topic"],
                    "question": q["question"],
                    "gold_sql": q["gold_sql"],
                    "pred_sql": resp.sql,
                    "exec_ok": exec_ok,
                    "exact_match": mismatch is None,
                    "result_mismatch": mismatch,
                    "bad_case": bc,
                    "error": resp.result.error,
                    "repair_rounds": resp.repair_rounds,
                    "prompt_tokens": resp.prompt_tokens,
                    "completion_tokens": resp.completion_tokens,
                    "latency_ms": resp.latency_ms,
                    "cost_cny": resp.cost_cny,
                }
            except Exception as exc:
                if sum(row["bad_case"] == "api_error" for row in records) < 2:
                    print(f"  [WARN {ver} {q['id']}] API call failed: {exc}")
                rec = {
                    "id": q["id"],
                    "tier": q["tier"],
                    "topic": q["topic"],
                    "question": q["question"],
                    "exec_ok": False,
                    "exact_match": False,
                    "bad_case": "api_error",
                    "error": str(exc),
                    "repair_rounds": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "latency_ms": 0.0,
                    "cost_cny": 0.0,
                }
            records.append(rec)
            if idx % 10 == 0 or idx == len(questions):
                acc_so_far = 100.0 * sum(r["exact_match"] for r in records) / len(records)
                print(f"  [{ver}] {idx}/{len(questions)} done | running accuracy: {acc_so_far:.1f}%")

        all_records[ver] = records
        summary[ver] = summarize_records(records)

    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": agent.model,
        "scoring": "field_contract_v1",
        "summary": summary,
        "records": all_records,
    }
    (RESULTS_DIR / "detailed_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _write_markdown_report(payload, RESULTS_DIR / "summary_report.md")
    print(f"\nSaved evaluation report to {RESULTS_DIR / 'summary_report.md'}")
    return payload


def _write_markdown_report(payload: dict, out_path: Path) -> None:
    s = payload["summary"]
    vers = list(s.keys())
    lines = [
        f"# Text-to-SQL 评测报告（模型：{payload['model']}）",
        f"> 评测时间：{payload['generated_at']} ｜ 题目数：{s[vers[0]]['n_questions']}",
        "",
        payload.get("report_note", "评分规则：按业务字段匹配并核对单位、精度和排序。"),
        "",
        "## 1. 核心指标消融对比（V0 → V1 → V2）",
        "",
        "| 版本 | SQL 执行成功率 | 结果准确率 (EX) | 平均延迟 (ms) | 平均 Prompt Tokens | 总费用 (CNY) | 自修复挽回题数 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for v in vers:
        r = s[v]
        lines.append(
            f"| **{v}** | {r['exec_success_pct']:.2f}% | **{r['exec_accuracy_pct']:.2f}%** | {r['avg_latency_ms']:.0f} | {r['avg_prompt_tokens']:.0f} | ¥{r['total_cost_cny']:.4f} | {r['repaired_success_count']} |"
        )

    lines.extend(["", "## 2. 分层难度准确率对比", "", "| 难度层级 | " + " | ".join(vers) + " |", "| --- | " + " | ".join(["---:"] * len(vers)) + " |"])
    tiers = sorted(s[vers[0]]["tier_accuracy_pct"].keys())
    for t in tiers:
        vals = " | ".join(f"{s[v]['tier_accuracy_pct'].get(t, 0):.1f}%" for v in vers)
        lines.append(f"| {t} | {vals} |")

    lines.extend(["", "## 3. Bad Case 归因分布", ""])
    for v in vers:
        bc = s[v]["bad_cases"]
        total_err = sum(bc.values())
        lines.append(f"### {v}（共 {total_err} 条错题）")
        if not bc:
            lines.append("- 无错题")
        else:
            for k, cnt in sorted(bc.items(), key=lambda x: -x[1]):
                lines.append(f"- `{k}`: {cnt} 条（{100.0 * cnt / total_err:.1f}%）")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run V0/V1/V2 Text-to-SQL benchmark")
    parser.add_argument("--versions", nargs="+", default=["V0", "V1", "V2"])
    parser.add_argument("--limit", type=int, default=None, help="Stratified subset size (e.g. 20 for quick test)")
    parser.add_argument("--model", type=str, default=None)
    args = parser.parse_args()
    run_evaluation(args.versions, limit=args.limit, model=args.model)
