import unittest
from decimal import Decimal

from agent.sql_sandbox import QueryResult
from eval.scoring import compare_results, load_contracts


def result(columns, *rows):
    return QueryResult(ok=True, sql="", columns=columns, rows=list(rows), row_count=len(rows))


class ScoringTests(unittest.TestCase):
    def test_matches_field_names_independently_of_column_order(self):
        gold = result(["purchases", "carts"], (30, 100))
        self.assertIsNone(compare_results(result(["carts", "purchases"], (100, 30)), gold))
        self.assertEqual(compare_results(result(["carts", "purchases"], (30, 100)), gold), "value_mismatch")
        self.assertEqual(compare_results(result(["other", "purchases"], (100, 30)), gold), "column_contract_mismatch")

    def test_integer_counts_are_exact(self):
        self.assertEqual(
            compare_results(result(["users"], (9950,)), result(["users"], (10_000,))),
            "value_mismatch",
        )
        self.assertEqual(
            compare_results(result(["users"], (True,)), result(["users"], (1,))),
            "value_mismatch",
        )
        self.assertIsNone(compare_results(result(["users"], (Decimal("10000"),)), result(["users"], (10_000,))))

    def test_rate_units_are_declared_and_small_rates_do_not_match_accidentally(self):
        gold = result(["retention_pct"], (4.70,))
        contract = {"aliases": {"retention_pct": ["retention_rate"]}, "ratio_aliases": ["retention_rate"]}
        self.assertIsNone(compare_results(result(["retention_rate"], (0.047,)), gold, contract))
        self.assertEqual(compare_results(result(["retention_rate"], (0.012,)), gold, contract), "value_mismatch")
        self.assertEqual(compare_results(result(["retention_pct"], (0.047,)), gold, contract), "value_mismatch")

    def test_ranked_lists_keep_order_and_unordered_lists_keep_duplicates(self):
        gold = result(["brand", "amount"], ("a", 10), ("b", 9))
        reversed_rows = result(["brand", "amount"], ("b", 9), ("a", 10))
        self.assertEqual(compare_results(reversed_rows, gold, {"ordered": True}), "ordered_result_mismatch")
        self.assertIsNone(compare_results(reversed_rows, gold))
        self.assertEqual(compare_results(result(["brand", "amount"], ("a", 10), ("a", 10)), gold), "value_mismatch")

    def test_empty_or_null_results_are_distinct(self):
        gold = result(["amount"])
        self.assertIsNone(compare_results(result(["amount"]), gold))
        self.assertEqual(compare_results(result(["unrelated"]), gold), "column_contract_mismatch")
        self.assertEqual(compare_results(result(["amount"], (None,)), gold), "row_count_mismatch")
        self.assertEqual(compare_results(result(["amount"], (0,)), result(["amount"], (None,))), "value_mismatch")

    def test_q099_recognizes_equivalent_group_labels_and_rates(self):
        contract = load_contracts()["Q099"]
        gold = result(["grp", "cohort_date", "d1_pct"], ("top", "2019-10-01", 17.28), ("bottom", "2019-10-25", 7.92))
        prediction = result(["cohort_date", "group_label", "d1_retention_pct"], ("2019-10-25", "bottom3", 7.92), ("2019-10-01", "top3", 17.28))
        self.assertIsNone(compare_results(prediction, gold, contract))

    def test_q094_recognizes_labeled_wide_results(self):
        contract = load_contracts()["Q094"]
        gold = result(["scope", "pct"], ("nov_full", 37.11), ("excl_11_15", 43.53), ("excl_11_14_17", 47.59))
        columns = ["nov_exclude_15_pct", "nov_exclude_14_17_pct", "nov_full_pct"]
        self.assertIsNone(compare_results(result(columns, (43.53, 47.59, 37.11)), gold, contract))
        self.assertEqual(compare_results(result(columns, (47.59, 43.53, 37.11)), gold, contract), "value_mismatch")

    def test_q080_accepts_boolean_equality_answers_to_numeric_reconciliation(self):
        contract = load_contracts()["Q080"]
        gold = result(["month", "cart_diff", "buy_diff"], ("nov", 0, 5))
        columns = ["month", "carted_match", "purchased_match"]
        self.assertIsNone(compare_results(result(columns, ("nov", True, False)), gold, contract))
        self.assertEqual(compare_results(result(columns, ("nov", True, True)), gold, contract), "value_mismatch")


if __name__ == "__main__":
    unittest.main()
