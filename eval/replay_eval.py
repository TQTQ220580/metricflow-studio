"""Re-score archived benchmark predictions against the checked-in DuckDB snapshot."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from agent.sql_sandbox import DEFAULT_DB, execute_sql
from eval.run_eval import BENCHMARK_PATH, RESULTS_DIR, ROOT, _write_markdown_report, result_bad_case, summarize_records
from eval.scoring import compare_results, load_contracts

ARCHIVE = ROOT / "data" / "eval" / "detailed_results.json"


def replay_predictions(archive_path: Path) -> dict:
    archive = json.loads(archive_path.read_text(encoding="utf-8"))
    questions = {q["id"]: q for q in json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))}
    contracts = load_contracts()

    @lru_cache(maxsize=None)
    def query(sql: str):
        return execute_sql(sql, db_path=DEFAULT_DB, max_rows=None)

    gold_results = {qid: query(q["gold_sql"]) for qid, q in questions.items()}
    for qid, result in gold_results.items():
        if not result.ok:
            raise ValueError(f"Cannot replay {qid}: gold query failed: {result.error}")

    records = {}
    for version, archived_records in archive["records"].items():
        if len(archived_records) != len(questions) or {r["id"] for r in archived_records} != questions.keys():
            raise ValueError(f"{version} does not contain exactly the original benchmark question IDs")
        version_records = []
        for old in archived_records:
            qid = old["id"]
            question = questions[qid]
            gold = gold_results[qid]
            if old["question"] != question["question"] or old.get("gold_sql", question["gold_sql"]) != question["gold_sql"]:
                raise ValueError(f"Archived question or gold SQL changed for {version}/{qid}")
            record = {**old, "legacy_exact_match": old["exact_match"]}
            if old.get("pred_sql"):
                pred = query(old["pred_sql"])
                mismatch = compare_results(pred, gold, contracts.get(qid))
                record.update(
                    exec_ok=pred.ok,
                    exact_match=mismatch is None,
                    error=pred.error,
                    result_mismatch=mismatch,
                    bad_case=result_bad_case(question, pred, gold, mismatch),
                )
            else:
                record.update(exec_ok=False, exact_match=False, result_mismatch="no_archived_sql")
            version_records.append(record)
        records[version] = version_records

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archived_at": archive["generated_at"],
        "model": archive["model"],
        "scoring": "field_contract_v1",
        "report_note": (
            f"本报告重放 {archive['generated_at']} 保存的 SQL，未重新调用模型。"
            "重新计算执行结果和评分，延迟、Token 和费用沿用原记录。"
        ),
        "summary": {version: summarize_records(rows) for version, rows in records.items()},
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR / "replay")
    args = parser.parse_args()
    report = replay_predictions(args.archive)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "detailed_results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _write_markdown_report(report, args.out_dir / "summary_report.md")
    for version, rows in report["records"].items():
        correct = sum(row["exact_match"] for row in rows)
        legacy_correct = sum(row["legacy_exact_match"] for row in rows)
        print(f"{version}: {correct}/{len(rows)} ({correct / len(rows):.2%}), previously {legacy_correct}/{len(rows)}")


if __name__ == "__main__":
    main()
