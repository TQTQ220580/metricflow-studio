"""Reviewed ChatBI queries for the independent JDsearch research dataset."""
from pathlib import Path
import time

import duckdb

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "jdsearch"

JDSEARCH_PRESETS = [
    {
        "question": "京东 JDsearch 解包后的搜索样本有多大，点击、加购和购买标记各有多少？",
        "tag": "京东搜索 · 样本对账",
        "table": "jdsearch_overview",
        "sql": """
SELECT query_rows AS "查询样本", candidate_slots AS "候选槽位",
       queries_without_signal AS "无正反馈查询",
       click_labels AS "点击标记", cart_labels AS "加购标记",
       purchase_labels AS "购买标记",
       ROUND(100.0 * unknown_category_slots / NULLIF(candidate_slots, 0), 2) AS "未知类目占比%"
FROM jdsearch_overview
""".strip(),
        "insight": "JDsearch 每行对应发布文件中的一个留出查询样本。候选商品标签互斥，0 无信号、1 点击、2 加购、3 购买。样本来自研究发布，结果用于离线诊断。",
    },
    {
        "question": "京东 JDsearch 不同查询词元长度的深度行为和购买标记占比是多少？",
        "tag": "京东搜索 · 查询词元",
        "table": "jdsearch_query_terms",
        "sql": """
SELECT term_band AS "编码词元数", query_rows AS "查询样本",
       queries_with_deep_signal AS "存在加购或购买标记的查询",
       ROUND(100.0 * queries_with_deep_signal / NULLIF(query_rows, 0), 2) AS "深度行为查询占比%",
       ROUND(100.0 * queries_with_purchase / NULLIF(query_rows, 0), 2) AS "购买标记查询占比%"
FROM jdsearch_query_terms
ORDER BY CASE term_band WHEN '1' THEN 1 WHEN '2' THEN 2
                        WHEN '3–4' THEN 3 WHEN '5+' THEN 4 ELSE 5 END
""".strip(),
        "insight": "按匿名词元个数分组，每行查询只计一次，零正反馈查询也在分母。词元长度与结果的关系属于观察差异。",
    },
    {
        "question": "京东 JDsearch 候选量前十的一级类目中，哪些点击标记占比高但加购或购买标记占比低？",
        "tag": "京东搜索 · 一级类目",
        "table": "jdsearch_categories",
        "sql": """
WITH ranked_categories AS (
    SELECT * FROM jdsearch_categories
    WHERE category_id <> 'unknown'
    ORDER BY candidate_slots DESC, category_id
    LIMIT 10
), baseline AS (
    SELECT SUM(click_labels)::DOUBLE / SUM(candidate_slots) AS click_share,
           SUM(cart_labels + purchase_labels)::DOUBLE / SUM(candidate_slots) AS deep_share
    FROM jdsearch_categories WHERE category_id <> 'unknown'
)
SELECT category_id AS "一级类目编码", candidate_slots AS "候选槽位",
       ROUND(100.0 * click_labels / NULLIF(candidate_slots, 0), 3) AS "点击标记占比%",
       ROUND(100.0 * (cart_labels + purchase_labels) / NULLIF(candidate_slots, 0), 3) AS "加购或购买标记占比%",
       CASE WHEN click_labels::DOUBLE / candidate_slots > click_share
             AND (cart_labels + purchase_labels)::DOUBLE / candidate_slots < deep_share
            THEN '复核候选' ELSE '—' END AS "相对已分类总体"
FROM ranked_categories CROSS JOIN baseline
ORDER BY candidate_slots DESC, category_id
""".strip(),
        "insight": "在候选量前十中，标记高于已分类总体点击标记率、低于总体深度标记率的类目。分母是查询×候选商品槽位。这是优先排查线索，互斥标签无法重建点击→加购的有序路径。",
    },
]


def run_jdsearch_query(question: str, preset: dict | None) -> dict:
    start = time.perf_counter()
    result = {
        "mode": "jdsearch_case",
        "version": "独立案例",
        "question": question,
        "sql": "",
        "ok": False,
        "error": None,
        "columns": [],
        "rows": [],
        "row_count": 0,
        "retrieved_tables": [],
        "retrieved_metrics": [],
        "cost_cny": 0.0,
    }
    if preset is None:
        result["error"] = "请点击左侧京东搜索案例的三个已验证问题。"
        result["insight"] = "京东搜索案例使用独立的聚合结果。"
    else:
        table = preset["table"]
        path = DATA_DIR / f"{table}.csv"
        if not path.is_file():
            result["error"] = "找不到 JDsearch 聚合结果，可按案例说明重新生成。"
            result["insight"] = "当前查询依赖已发布的聚合表。"
        else:
            with duckdb.connect() as connection:
                # The path and SQL only come from the built-in case definitions.
                types = {"category_id": "VARCHAR"} if table == "jdsearch_categories" else None
                csv_data = connection.read_csv(str(path), header=True, dtype=types)
                csv_data.create_view(table)
                cursor = connection.execute(preset["sql"])
                rows = cursor.fetchall()
                result.update(
                    sql=preset["sql"], ok=True, columns=[c[0] for c in cursor.description],
                    rows=[list(row) for row in rows], row_count=len(rows),
                    retrieved_tables=[table], insight=preset["insight"],
                )
    result["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
    return result
