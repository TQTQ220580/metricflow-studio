"""V0 / V1 / V2 Text-to-SQL & Business Attribution Agent (DeepSeek / OpenAI-compatible)."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openai import OpenAI

from agent.sql_sandbox import DEFAULT_DB, QueryResult, execute_sql, extract_sql
from semantic.retriever import SemanticRetriever

# DeepSeek V3 reference pricing (CNY per 1M tokens, approximate public pricing)
DEFAULT_INPUT_PRICE_CNY = 2.0 / 1_000_000
DEFAULT_OUTPUT_PRICE_CNY = 8.0 / 1_000_000


@dataclass
class AgentResponse:
    version: str
    question: str
    sql: str
    result: QueryResult
    retrieved_tables: list[str] = field(default_factory=list)
    retrieved_metrics: list[str] = field(default_factory=list)
    repair_rounds: int = 0
    repair_trace: list[dict[str, str]] = field(default_factory=list)
    insight: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    cost_cny: float = 0.0


def build_llm_client(api_key: str | None = None, base_url: str | None = None) -> OpenAI:
    key = api_key or os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "未检测到 API Key。请先设置环境变量 DEEPSEEK_API_KEY（或 OPENAI_API_KEY）。"
        )
    url = base_url or os.getenv("DEEPSEEK_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "https://api.deepseek.com"
    # Avoid brotli/zstd decompressor incompatibility in older Python environments
    return OpenAI(
        api_key=key,
        base_url=url,
        timeout=60.0,
        default_headers={"Accept-Encoding": "identity"},
    )


class EcommerceDataAgent:
    def __init__(
        self,
        db_path: Path = DEFAULT_DB,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        client: OpenAI | None = None,
    ):
        self.db_path = db_path
        self.model = model or os.getenv("LLM_MODEL", "deepseek-chat")
        self.retriever = SemanticRetriever()
        self._client = client
        self._api_key = api_key
        self._base_url = base_url

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = build_llm_client(self._api_key, self._base_url)
        return self._client

    def _chat(self, messages: list[dict[str, str]], temperature: float = 0.0) -> tuple[str, int, int]:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
        )
        content = resp.choices[0].message.content or ""
        usage = resp.usage
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        return content, p_tok, c_tok

    def _build_messages(self, question: str, version: str) -> tuple[list[dict[str, str]], dict[str, Any]]:
        if version == "V0":
            # Baseline: raw table/column names without business definitions, no pruning, no few-shots
            schema_text = self.retriever.format_schema(None, include_descriptions=False)
            sys_prompt = (
                "你是 DuckDB SQL 助手。根据以下表结构，直接输出一条可执行的 DuckDB SELECT SQL 回答用户问题。"
                "只输出 SQL 代码块，不要输出额外解释。\n\n"
                f"数据库表结构：\n{schema_text}"
            )
            return [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": question},
            ], {"tables": list(self.retriever.tables.keys()), "metrics": [], "few_shots": []}

        # V1 & V2: Schema Pruning + Metric Semantic RAG
        ctx = self.retriever.retrieve(
            question,
            top_tables=5,
            top_metrics=3,
            top_fewshots=3 if version == "V2" else 0,
        )
        schema_text = self.retriever.format_schema(ctx["tables"], include_descriptions=True)
        metric_text = self.retriever.format_metrics(ctx["metrics"])

        sys_parts = [
            "你是资深商业数据分析师兼 DuckDB SQL 专家。请严格遵循以下业务口径与数据库 Schema，生成一条精准、只读的 DuckDB SELECT/WITH SQL。",
            "硬性规则：\n"
            "1. 只输出 ```sql ... ``` 代码块，不要输出多余文字。\n"
            "2. 日期比较使用 DATE '2019-11-01' 格式；品牌名与品类名为小写英文。\n"
            "3. 汇总转化率或留存率时使用加权口径 SUM(分子)/SUM(分母)，切勿对百分比列直接 AVG。\n"
            "4. 涉及留存率查询时必须加 WHERE observable = TRUE。\n"
            "5. 涉及数值结果请使用 ROUND(..., 2) 或保留合理小数位，避免除零用 NULLIF。",
            f"【精选相关表结构（Schema 剪枝 Top {len(ctx['tables'])}）】\n{schema_text}",
            f"【匹配业务口径与避坑提醒（Semantic RAG）】\n{metric_text}",
        ]
        if version == "V2" and ctx["few_shots"]:
            fs_text = self.retriever.format_few_shots(ctx["few_shots"])
            sys_parts.append(f"【相似业务 SQL 参考（Dynamic Few-Shot）】\n{fs_text}")

        return [
            {"role": "system", "content": "\n\n".join(sys_parts)},
            {"role": "user", "content": question},
        ], ctx

    def _summarize_insight(self, question: str, sql: str, res: QueryResult) -> tuple[str, int, int]:
        preview_rows = res.rows[:12]
        table_preview = f"列名: {res.columns}\n前 {len(preview_rows)} 行: {preview_rows}"
        messages = [
            {
                "role": "system",
                "content": "你是资深电商策略数据分析师。基于查询结果，用 2~3 句简洁中文给出直接结论和 1 条业务解读/建议，必须忠实于返回数字，严禁编造。",
            },
            {
                "role": "user",
                "content": f"业务问题：{question}\n执行 SQL：{sql}\n查询结果（共 {res.row_count} 行）：\n{table_preview}",
            },
        ]
        return self._chat(messages, temperature=0.2)

    def ask(self, question: str, version: str = "V2", with_insight: bool = False) -> AgentResponse:
        if version not in {"V0", "V1", "V2"}:
            raise ValueError(f"Unsupported version: {version}")

        t0 = time.perf_counter()
        messages, ctx = self._build_messages(question, version)
        raw, p_tok, c_tok = self._chat(messages, temperature=0.0)
        sql = extract_sql(raw)
        res = execute_sql(sql, db_path=self.db_path)

        repair_rounds = 0
        repair_trace: list[dict[str, str]] = []

        # V2: Up to 2 rounds of execution self-repair (handles syntax/schema errors or empty result)
        if version == "V2":
            max_repairs = 2
            while repair_rounds < max_repairs and (not res.ok or res.row_count == 0):
                repair_rounds += 1
                reason = f"DuckDB 执行报错：{res.error}" if not res.ok else "SQL 执行成功但返回 0 行结果（请检查日期格式、字段大小写或过滤条件是否过严）。"
                repair_trace.append({"round": str(repair_rounds), "failed_sql": sql, "reason": reason})
                messages.append({"role": "assistant", "content": f"```sql\n{sql}\n```"})
                messages.append({
                    "role": "user",
                    "content": f"{reason}\n请修正后重新只输出一条 DuckDB ```sql ... ``` 查询。",
                })
                raw, rp, rc = self._chat(messages, temperature=0.0)
                p_tok += rp
                c_tok += rc
                sql = extract_sql(raw)
                res = execute_sql(sql, db_path=self.db_path)

        insight = ""
        if with_insight and res.ok and res.row_count > 0:
            ins, ip, ic = self._summarize_insight(question, sql, res)
            insight = ins.strip()
            p_tok += ip
            c_tok += ic

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        cost_cny = round(p_tok * DEFAULT_INPUT_PRICE_CNY + c_tok * DEFAULT_OUTPUT_PRICE_CNY, 6)

        return AgentResponse(
            version=version,
            question=question,
            sql=sql,
            result=res,
            retrieved_tables=ctx["tables"],
            retrieved_metrics=[m["name"] for m in ctx["metrics"]],
            repair_rounds=repair_rounds,
            repair_trace=repair_trace,
            insight=insight,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            latency_ms=latency_ms,
            cost_cny=cost_cny,
        )
