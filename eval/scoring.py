"""Compare benchmark results by field meaning, declared units, and row order."""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from agent.sql_sandbox import QueryResult


def load_contracts() -> dict:
    path = Path(__file__).with_name("scoring_contracts.yaml")
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    for question_id in spec["ordered"]:
        spec["questions"][question_id] = {**spec["questions"].get(question_id, {}), "ordered": True}
    return spec["questions"]


def _equal_cell(actual: Any, expected: Any, scale: float, tolerance: float) -> bool:
    if expected is None or isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, (int, float, Decimal)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float, Decimal)):
            return False
        if isinstance(expected, int) or tolerance == 0:
            return Decimal(str(actual)) * Decimal(str(scale)) == Decimal(str(expected))
        return math.isclose(float(actual) * scale, float(expected), abs_tol=tolerance, rel_tol=0.0)
    if isinstance(expected, date) and not isinstance(expected, datetime):
        if isinstance(actual, datetime) and actual.time() == time.min:
            actual = actual.date()
    if isinstance(expected, str) and isinstance(actual, str):
        return actual.strip().casefold() == expected.strip().casefold()
    return actual == expected


def _match_unordered(edges: Sequence[Sequence[int]]) -> bool:
    """Match each expected row to a distinct prediction, including duplicate rows."""
    owners: dict[int, int] = {}

    def assign(row: int, visited: set[int]) -> bool:
        for index in edges[row]:
            if index in visited:
                continue
            visited.add(index)
            if index not in owners or assign(owners[index], visited):
                owners[index] = row
                return True
        return False

    return all(assign(row, set()) for row in range(len(edges)))


def _reshape_wide_result(pred: QueryResult, spec: dict) -> QueryResult:
    if not spec or len(pred.rows) != 1:
        return pred
    columns = [name.strip().casefold() for name in pred.columns]
    value_columns = spec["value_columns"]
    if any(columns.count(name) != 1 for name in value_columns):
        return pred
    row = pred.rows[0]
    rows = [(label, row[columns.index(name)]) for name, label in value_columns.items()]
    return replace(pred, columns=[spec["label_field"], spec["value_field"]], rows=rows, row_count=len(rows))


def compare_results(pred: QueryResult, gold: QueryResult, contract: dict | None = None) -> str | None:
    """Return the first mismatch category, or None if the result satisfies the contract."""
    spec = contract or {}
    if not pred.ok or not gold.ok:
        return "execution_error"
    pred = _reshape_wide_result(pred, spec.get("wide", {}))
    if len(pred.rows) != len(gold.rows):
        return "row_count_mismatch"

    columns = [name.strip().casefold() for name in pred.columns]
    ratios = set(spec.get("ratio_aliases", []))
    percents = set(spec.get("percent_aliases", []))
    aliases = spec.get("aliases", {})
    tolerances = spec.get("tolerances", {})
    labels = spec.get("labels", {})
    zero_flags = spec.get("zero_flags", {})
    field_pairs = []
    for gold_index, name in enumerate(gold.columns):
        field = name.strip().casefold()
        if field in spec.get("optional", []):
            continue
        flag_name = zero_flags.get(field)
        allowed = {field, *aliases.get(field, [])}
        matches = [index for index, col in enumerate(columns) if col in allowed]
        if not matches and flag_name is not None:
            matches = [index for index, col in enumerate(columns) if col == flag_name]
        if len(matches) != 1:
            return "column_contract_mismatch"
        pred_index = matches[0]
        pred_name = columns[pred_index]
        scale = 100 if pred_name in ratios else 0.01 if pred_name in percents else 1
        tolerance = tolerances.get(field, 0.0050001)
        field_pairs.append((gold_index, pred_index, scale, tolerance, labels.get(field, {}), pred_name == flag_name))
    if not field_pairs or len({pred_index for _, pred_index, *_ in field_pairs}) != len(field_pairs):
        return "column_contract_mismatch"

    def row_matches(actual: tuple, expected: tuple) -> bool:
        for gold_index, pred_index, scale, tolerance, label_map, zero_flag in field_pairs:
            value = actual[pred_index]
            if label_map and isinstance(value, str):
                value = label_map.get(value.strip().casefold(), value)
            target = expected[gold_index]
            if zero_flag and target is not None:
                target = target == 0
            if not _equal_cell(value, target, scale, tolerance):
                return False
        return True

    if all(row_matches(actual, expected) for actual, expected in zip(pred.rows, gold.rows)):
        return None
    if spec.get("ordered"):
        return "ordered_result_mismatch"
    edges = [[index for index, actual in enumerate(pred.rows) if row_matches(actual, expected)] for expected in gold.rows]
    return None if _match_unordered(edges) else "value_mismatch"
