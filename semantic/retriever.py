"""Lightweight hybrid retriever for Schema Pruning, Metric RAG, and Dynamic Few-Shot."""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

SEMANTIC_PATH = Path(__file__).resolve().parent / "metrics.yaml"


def _tokenize(text: str) -> list[str]:
    """Mixed Chinese character bigram + English/number word tokenizer."""
    s = text.lower()
    words = re.findall(r"[a-z0-9_]+", s)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", s)
    cjk_tokens: list[str] = []
    for run in cjk_runs:
        cjk_tokens.extend(list(run))
        cjk_tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return words + cjk_tokens


def _bm25_score(query_tokens: list[str], doc_tokens: list[str], idf: dict[str, float], avgdl: float) -> float:
    tf = Counter(doc_tokens)
    dl = len(doc_tokens) or 1
    k1, b = 1.5, 0.75
    score = 0.0
    for tok in set(query_tokens):
        if tok not in tf:
            continue
        f = tf[tok]
        score += idf.get(tok, 0.5) * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / max(avgdl, 1.0)))
    return score


class SemanticRetriever:
    def __init__(self, yaml_path: Path = SEMANTIC_PATH):
        self.spec = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        self.tables: dict[str, dict[str, Any]] = self.spec["tables"]
        self.metrics: list[dict[str, Any]] = self.spec["metrics"]
        self.few_shots: list[dict[str, Any]] = self.spec["few_shots"]
        self._build_index()

    def _build_index(self) -> None:
        self._table_docs = {}
        for name, info in self.tables.items():
            raw = " ".join([
                name,
                info.get("description", ""),
                " ".join(info.get("keywords", [])),
                " ".join(f"{col} {desc}" for col, desc in info.get("columns", {}).items()),
            ])
            self._table_docs[name] = _tokenize(raw)

        self._metric_docs = [
            _tokenize(" ".join([
                m["name"],
                " ".join(m.get("aliases", [])),
                m.get("definition", ""),
                m.get("table", ""),
                m.get("pitfall", ""),
            ]))
            for m in self.metrics
        ]

        self._fs_docs = [
            _tokenize(fs["question"] + " " + " ".join(fs.get("tables", [])))
            for fs in self.few_shots
        ]

        all_docs = list(self._table_docs.values()) + self._metric_docs + self._fs_docs
        n_docs = len(all_docs)
        df = Counter(tok for doc in all_docs for tok in set(doc))
        self._idf = {tok: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0) for tok, freq in df.items()}
        self._avgdl = sum(len(d) for d in all_docs) / max(n_docs, 1)

    def retrieve(self, question: str, top_tables: int = 5, top_metrics: int = 3, top_fewshots: int = 3) -> dict[str, Any]:
        q_lower = question.lower()
        q_tokens = _tokenize(question)

        # 1. Rank metrics first (high business-rule value)
        metric_scores = []
        for idx, m in enumerate(self.metrics):
            s = _bm25_score(q_tokens, self._metric_docs[idx], self._idf, self._avgdl)
            # Exact alias boost
            for alias in [m["name"], *m.get("aliases", [])]:
                if alias.lower() in q_lower:
                    s += 6.0
            metric_scores.append((s, m))
        metric_scores.sort(key=lambda x: -x[0])
        selected_metrics = [m for s, m in metric_scores[:top_metrics] if s > 1.5]

        # 2. Rank tables (with boost from matched metrics & exact keyword hits)
        boosted_tables = set()
        for m in selected_metrics:
            for t in re.findall(r"[a-z_]+", m.get("table", "")):
                if t in self.tables:
                    boosted_tables.add(t)

        table_scores = []
        for name, info in self.tables.items():
            s = _bm25_score(q_tokens, self._table_docs[name], self._idf, self._avgdl)
            for kw in info.get("keywords", []):
                if kw.lower() in q_lower:
                    s += 4.5
            if name in q_lower:
                s += 8.0
            if name in boosted_tables:
                s += 3.5
            table_scores.append((s, name))
        table_scores.sort(key=lambda x: -x[0])
        selected_tables = [name for _, name in table_scores[:top_tables]]

        # 3. Rank few-shots
        fs_scores = []
        for idx, fs in enumerate(self.few_shots):
            s = _bm25_score(q_tokens, self._fs_docs[idx], self._idf, self._avgdl)
            if any(t in selected_tables[:3] for t in fs.get("tables", [])):
                s += 2.0
            fs_scores.append((s, fs))
        fs_scores.sort(key=lambda x: -x[0])
        selected_fs = [fs for s, fs in fs_scores[:top_fewshots] if s > 1.5]

        return {
            "tables": selected_tables,
            "metrics": selected_metrics,
            "few_shots": selected_fs,
        }

    def format_schema(self, table_names: list[str] | None = None, include_descriptions: bool = True) -> str:
        names = table_names or list(self.tables.keys())
        blocks = []
        for name in names:
            info = self.tables[name]
            header = f"TABLE {name}" + (f" -- {info['description']}" if include_descriptions else "")
            cols = [
                f"  - {col}: {desc}" if include_descriptions else f"  - {col}: {desc.split(',')[0]}"
                for col, desc in info["columns"].items()
            ]
            blocks.append(header + "\n" + "\n".join(cols))
        return "\n\n".join(blocks)

    def format_metrics(self, metrics: list[dict[str, Any]]) -> str:
        if not metrics:
            return "（无特殊业务口径补充）"
        parts = []
        for m in metrics:
            parts.append(
                f"- **{m['name']}**（表：{m['table']}）\n"
                f"  定义：{m['definition']}\n"
                f"  参考写法：{m['formula']}\n"
                f"  易错提醒：{m['pitfall']}"
            )
        return "\n".join(parts)

    def format_few_shots(self, few_shots: list[dict[str, Any]]) -> str:
        if not few_shots:
            return ""
        parts = []
        for i, fs in enumerate(few_shots, 1):
            parts.append(f"示例 {i} 问题：{fs['question']}\n```sql\n{fs['sql'].strip()}\n```")
        return "\n\n".join(parts)
