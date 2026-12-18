"""Build aggregate MetricFlow views from the two extracted JDsearch text files."""
import argparse
from pathlib import Path

import duckdb


RESULTS = Path(__file__).resolve().parents[2] / "data" / "jdsearch"
INPUTS = ("user_behavior_data.txt", "product_meta_data.txt")
TABLES = ("jdsearch_overview", "jdsearch_query_terms", "jdsearch_categories")


def prepare(connection, behavior_path, product_path):
    connection.execute("""
        CREATE TEMP TABLE search_rows AS
        SELECT
            row_number() OVER () AS search_row,
            CASE WHEN "query" IS NULL OR "query" = '-1' THEN NULL
                 ELSE len(string_split("query", chr(24))) END AS term_count,
            string_split(coalesce(candidate_wid_list, ''), '_') AS items,
            string_split(coalesce(candidate_label_list, ''), '_') AS labels
        FROM read_csv(?, delim = e'\t', header = true, all_varchar = true, quote = '',
                      max_line_size = 4000000)
    """, [str(behavior_path)])
    malformed = connection.execute("""
        SELECT count(*) FROM search_rows
        WHERE len(items) <> len(labels)
           OR (items = ['']) <> (labels = [''])
    """).fetchone()[0]
    if malformed:
        raise ValueError(f"{malformed:,} query rows have unaligned candidates and labels")
    connection.execute("""
        CREATE TEMP TABLE candidates AS
        SELECT search_row, TRY_CAST(raw_item AS UINTEGER) AS wid,
               TRY_CAST(raw_label AS DOUBLE) AS label
        FROM (
            SELECT search_row, unnest(items) AS raw_item, unnest(labels) AS raw_label
            FROM search_rows WHERE items <> ['']
        )
    """)
    malformed = connection.execute("""
        SELECT count(*) FROM candidates WHERE wid IS NULL
           OR label IS NULL OR label NOT IN (0, 1, 2, 3)
    """).fetchone()[0]
    if malformed:
        raise ValueError(f"{malformed:,} candidates have an invalid item ID or label")
    connection.execute("""
        CREATE TEMP TABLE metadata AS
        SELECT CAST(wid AS UINTEGER) AS wid, TRY_CAST(cate_id_1 AS UINTEGER) AS category_id
        FROM read_csv(?, delim = e'\t', header = true, all_varchar = true, quote = '',
                      max_line_size = 4000000)
    """, [str(product_path)])
    connection.execute("""
        CREATE TEMP TABLE category_map AS
        SELECT wid, count(*) AS source_rows,
               count(DISTINCT category_id) AS distinct_categories,
               CASE WHEN count(DISTINCT category_id) = 1 THEN min(category_id) END AS category_id
        FROM metadata GROUP BY wid
    """)
    connection.execute("""
        CREATE TEMP TABLE per_query AS
        SELECT search_rows.search_row, term_count, count(wid) AS candidate_count,
               count(*) FILTER (WHERE label = 1) AS click_labels,
               count(*) FILTER (WHERE label = 2) AS cart_labels,
               count(*) FILTER (WHERE label = 3) AS purchase_labels,
               count(DISTINCT wid) AS distinct_candidates
        FROM search_rows LEFT JOIN candidates USING (search_row)
        GROUP BY search_rows.search_row, term_count
    """)


def summarize(connection):
    connection.execute("""
        CREATE TEMP TABLE jdsearch_categories AS
        SELECT coalesce(category_id::VARCHAR, 'unknown') AS category_id,
               count(*) AS candidate_slots,
               count(DISTINCT search_row) AS query_rows,
               count(*) FILTER (WHERE label = 1) AS click_labels,
               count(*) FILTER (WHERE label = 2) AS cart_labels,
               count(*) FILTER (WHERE label = 3) AS purchase_labels
        FROM candidates LEFT JOIN category_map USING (wid)
        GROUP BY 1
    """)
    connection.execute("""
        CREATE TEMP TABLE jdsearch_query_terms AS
        WITH grouped AS (
            SELECT CASE WHEN term_count IS NULL THEN 'unknown'
                        WHEN term_count = 1 THEN '1'
                        WHEN term_count = 2 THEN '2'
                        WHEN term_count <= 4 THEN '3–4'
                        ELSE '5+' END AS term_band,
                   candidate_count, click_labels, cart_labels, purchase_labels
            FROM per_query
        )
        SELECT term_band, count(*) AS query_rows,
               count(*) FILTER (WHERE candidate_count > 0) AS queries_with_candidates,
               count(*) FILTER (WHERE click_labels + cart_labels + purchase_labels > 0) AS queries_with_signal,
               count(*) FILTER (WHERE cart_labels + purchase_labels > 0) AS queries_with_deep_signal,
               count(*) FILTER (WHERE purchase_labels > 0) AS queries_with_purchase,
               CAST(sum(candidate_count) AS BIGINT) AS candidate_slots
        FROM grouped GROUP BY term_band
    """)
    connection.execute("""
        CREATE TEMP TABLE jdsearch_overview AS
        SELECT count(*) AS query_rows,
               count(*) FILTER (WHERE candidate_count = 0) AS queries_without_candidates,
               count(*) FILTER (WHERE click_labels + cart_labels + purchase_labels = 0) AS queries_without_signal,
               count(*) FILTER (WHERE cart_labels + purchase_labels > 0) AS queries_with_deep_signal,
               count(*) FILTER (WHERE purchase_labels > 0) AS queries_with_purchase,
               count(*) FILTER (WHERE candidate_count > 200) AS queries_over_200_candidates,
               CAST(sum(candidate_count - distinct_candidates) AS BIGINT) AS duplicate_candidate_slots,
               CAST(sum(candidate_count) AS BIGINT) AS candidate_slots,
               CAST(sum(click_labels) AS BIGINT) AS click_labels,
               CAST(sum(cart_labels) AS BIGINT) AS cart_labels,
               CAST(sum(purchase_labels) AS BIGINT) AS purchase_labels,
               (SELECT count(*) FROM metadata) AS metadata_rows,
               (SELECT count(*) FROM category_map) AS metadata_items,
               (SELECT count(*) FROM category_map WHERE distinct_categories > 1) AS conflicting_category_items,
               coalesce((SELECT candidate_slots FROM jdsearch_categories WHERE category_id = 'unknown'), 0)
                   AS unknown_category_slots
        FROM per_query
    """)


def verify(connection):
    checks = connection.execute("""
        SELECT
            o.query_rows = (SELECT sum(query_rows) FROM jdsearch_query_terms),
            o.candidate_slots = (SELECT sum(candidate_slots) FROM jdsearch_query_terms),
            o.candidate_slots = (SELECT sum(candidate_slots) FROM jdsearch_categories),
            o.click_labels = (SELECT sum(click_labels) FROM jdsearch_categories),
            o.cart_labels = (SELECT sum(cart_labels) FROM jdsearch_categories),
            o.purchase_labels = (SELECT sum(purchase_labels) FROM jdsearch_categories),
            o.queries_with_purchase = (SELECT sum(queries_with_purchase) FROM jdsearch_query_terms),
            o.queries_with_deep_signal = (SELECT sum(queries_with_deep_signal) FROM jdsearch_query_terms),
            o.queries_over_200_candidates = 0,
            o.query_rows > 0
        FROM jdsearch_overview AS o
    """).fetchone()
    if not all(checks):
        raise ValueError(f"JDsearch reconciliation failed: {checks}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path, help="Directory containing the two extracted JDsearch files")
    parser.add_argument("--output", type=Path, default=RESULTS)
    args = parser.parse_args()
    paths = [args.data_dir / name for name in INPUTS]
    if not all(path.is_file() for path in paths):
        parser.error(f"Expected {' and '.join(INPUTS)} in {args.data_dir}")
    args.output.mkdir(exist_ok=True, parents=True)
    with duckdb.connect() as connection:
        connection.execute("SET threads = 4")
        connection.execute("SET memory_limit = '4GB'")
        prepare(connection, *paths)
        print("Parsed source files and validated candidate labels.", flush=True)
        summarize(connection)
        verify(connection)
        order = {"jdsearch_query_terms": "term_band", "jdsearch_categories": "category_id"}
        for table in TABLES:
            query = f"SELECT * FROM {table}"
            if table in order:
                query += f" ORDER BY {order[table]}"
            connection.sql(query).write_csv(str(args.output / f"{table}.csv"), header=True)
        print(connection.sql("SELECT * FROM jdsearch_overview").fetchall()[0])


if __name__ == "__main__":
    main()
