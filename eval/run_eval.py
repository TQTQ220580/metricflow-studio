"""Run V0 / V1 / V2 ablation benchmark evaluation with result-set matching & Bad Case taxonomy."""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.pipeline import EcommerceDataAgent
from agent.sql_sandbox import DEFAULT_DB, execute_sql

BENCHMARK_PATH = ROOT / "eval" / "benchmark_120.json"
RESULTS_DIR = ROOT / "eval" / "results"


def _normalize_cell(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (bool,)):
        return v
    if isinstance(v, (int, float, Decimal)):
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return str(f)
        return f
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    s = str(v).strip().lower()
    # Try numeric parse for string-encoded numbers
    try:
        return float(s)
    except ValueError:
        return s


def _cell_match(a: Any, b: Any, rel_tol: float = 1e-2, abs_tol: float = 0.05) -> bool:
    na, nb = _normalize_cell(a), _normalize_cell(b)
    if na is None and nb is None:
        return True
    if isinstance(na, (int, float)) and isinstance(nb, (int, float)):
        if math.isclose(na, nb, rel_tol=rel_tol, abs_tol=abs_tol):
            return True
        # Handle decimal vs percentage representation (e.g. 0.4759 vs 47.59)
        if abs(na) <= 1.0 and abs(nb) > 1.0 and math.isclose(na * 100.0, nb, rel_tol=rel_tol, abs_tol=0.1):
            return True
        if abs(nb) <= 1.0 and abs(na) > 1.0 and math.isclose(na, nb * 100.0, rel_tol=rel_tol, abs_tol=0.1):
            return True
        return False
    return str(na) == str(nb)


def results_equivalent(pred_rows: list[tuple], gold_rows: list[tuple]) -> bool:
    """Compare query results invariant to column names and minor floating/order differences."""
    if len(pred_rows) != len(gold_rows):
        return False
    if not gold_rows:
        return True

    # Each gold row's values must appear in the corresponding predicted row (allows extra helper cols)
    def row_matches(p_row: tuple, g_row: tuple) -> bool:
        p_vals = list(p_row)
        used = [False] * len(p_vals)
        for gv in g_row:
            found = False
            for idx, pv in enumerate(p_vals):
                if not used[idx] and _cell_match(pv, gv):
                    used[idx] = True
                    found = True
                    break
            if not found:
                return False
        return True

    # Direct ordered match first
    if all(row_matches(pr, gr) for pr, gr in zip(pred_rows, gold_rows)):
        return True
    # Unordered match fallback for small result sets
    if len(gold_rows) <= 25:
        used_p = [False] * len(pred_rows)
        for gr in gold_rows:
            matched = False
            for idx, pr in enumerate(pred_rows):
                if not used_p[idx] and row_matches(pr, gr):
                    used_p[idx] = True
                    matched = True
                    break
            if not matched:
                return False
        return True
    return False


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
        tier_stats: dict[str, list[bool]] = defaultdict(list)
        bad_cases = Counter()

        for idx, q in enumerate(questions, 1):
            try:
                resp = agent.ask(q["question"], version=ver, with_insight=False)
                gres = gold_cache[q["id"]]
                exec_ok = resp.result.ok
                exact = exec_ok and results_equivalent(resp.result.rows, gres.rows)
                bc = None if exact else classify_bad_case(
                    q, resp.sql, exec_ok, resp.result.error, resp.result.row_count, gres.row_count
                )
                if bc:
                    bad_cases[bc] += 1
                rec = {
                    "id": q["id"],
                    "tier": q["tier"],
                    "topic": q["topic"],
                    "question": q["question"],
                    "gold_sql": q["gold_sql"],
                    "pred_sql": resp.sql,
                    "exec_ok": exec_ok,
                    "exact_match": exact,
                    "bad_case": bc,
                    "error": resp.result.error,
                    "repair_rounds": resp.repair_rounds,
                    "prompt_tokens": resp.prompt_tokens,
                    "completion_tokens": resp.completion_tokens,
                    "latency_ms": resp.latency_ms,
                    "cost_cny": resp.cost_cny,
                }
            except Exception as exc:
                bad_cases["api_error"] += 1
                if bad_cases["api_error"] <= 2:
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
            tier_stats[q["tier"]].append(rec["exact_match"])
            if idx % 10 == 0 or idx == len(questions):
                acc_so_far = 100.0 * sum(r["exact_match"] for r in records) / len(records)
                print(f"  [{ver}] {idx}/{len(questions)} done | running accuracy: {acc_so_far:.1f}%")

        n = len(records)
        exec_rate = 100.0 * sum(r["exec_ok"] for r in records) / n
        ex_acc = 100.0 * sum(r["exact_match"] for r in records) / n
        avg_lat = sum(r["latency_ms"] for r in records) / n
        avg_ptok = sum(r["prompt_tokens"] for r in records) / n
        tot_cost = sum(r["cost_cny"] for r in records)
        repaired_cnt = sum(1 for r in records if r["repair_rounds"] > 0 and r["exact_match"])

        all_records[ver] = records
        summary[ver] = {
            "n_questions": n,
            "exec_success_pct": round(exec_rate, 2),
            "exec_accuracy_pct": round(ex_acc, 2),
            "avg_latency_ms": round(avg_lat, 1),
            "avg_prompt_tokens": round(avg_ptok, 1),
            "total_cost_cny": round(tot_cost, 4),
            "repaired_success_count": repaired_cnt,
            "tier_accuracy_pct": {
                t: round(100.0 * sum(v) / len(v), 2) for t, v in sorted(tier_stats.items())
            },
            "bad_cases": dict(bad_cases),
        }

    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": agent.model,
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
