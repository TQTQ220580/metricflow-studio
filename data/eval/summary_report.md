# Text-to-SQL 评测报告（模型：deepseek-chat）
> 评测时间：2026-12-17 23:03:26 ｜ 题目数：120

## 1. 核心指标消融对比（V0 → V1 → V2）

| 版本 | SQL 执行成功率 | 结果准确率 (EX) | 平均延迟 (ms) | 平均 Prompt Tokens | 总费用 (CNY) | 自修复挽回题数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **V0** | 99.17% | **45.83%** | 794 | 969 | ¥0.3293 | 0 |
| **V1** | 100.00% | **79.17%** | 976 | 1388 | ¥0.4382 | 0 |
| **V2** | 99.17% | **82.50%** | 864 | 1851 | ¥0.5517 | 0 |

## 2. 分层难度准确率对比

| 难度层级 | V0 | V1 | V2 |
| --- | ---: | ---: | ---: |
| L1_single_table | 56.7% | 96.7% | 96.7% |
| L2_multi_table | 56.7% | 93.3% | 93.3% |
| L3_metric_pitfall | 40.0% | 80.0% | 86.7% |
| L4_diagnosis_attribution | 30.0% | 46.7% | 53.3% |

## 3. Bad Case 归因分布

### V0（共 65 条错题）
- `empty_result_filter_error`: 26 条（40.0%）
- `aggregation_or_value_mismatch`: 23 条（35.4%）
- `metric_definition_error`: 11 条（16.9%）
- `filter_or_grain_mismatch`: 4 条（6.2%）
- `schema_hallucination`: 1 条（1.5%）

### V1（共 25 条错题）
- `aggregation_or_value_mismatch`: 14 条（56.0%）
- `metric_definition_error`: 6 条（24.0%）
- `filter_or_grain_mismatch`: 5 条（20.0%）

### V2（共 21 条错题）
- `aggregation_or_value_mismatch`: 11 条（52.4%）
- `filter_or_grain_mismatch`: 5 条（23.8%）
- `metric_definition_error`: 4 条（19.0%）
- `schema_hallucination`: 1 条（4.8%）
