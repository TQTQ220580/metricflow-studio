"""Generate and validate a 120-question stratified Text-to-SQL benchmark against warehouse.duckdb."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.sql_sandbox import DEFAULT_DB, execute_sql

OUT_PATH = ROOT / "eval" / "benchmark_120.json"


def build_questions() -> list[dict]:
    items: list[dict] = []

    def add(tier: str, category: str, question: str, gold_sql: str, expected_tables: list[str], pitfall: str = ""):
        items.append({
            "id": f"Q{len(items) + 1:03d}",
            "tier": tier,
            "topic": category,
            "question": question,
            "gold_sql": gold_sql.strip(),
            "expected_tables": expected_tables,
            "pitfall": pitfall,
        })

    # ==================== L1: 单表聚合与筛选 (30 题) ====================
    add("L1_single_table", "大盘KPI", "2019年11月的月活跃用户数（MAU）和记录购买金额分别是多少？",
        "SELECT active_users, ROUND(recorded_amount, 2) AS recorded_amount FROM kpi_monthly WHERE month = DATE '2019-11-01'",
        ["kpi_monthly"])
    add("L1_single_table", "大盘KPI", "2019年10月的月购买买家数和每买家记录金额是多少？",
        "SELECT buyers, ROUND(amount_per_buyer, 2) AS amount_per_buyer FROM kpi_monthly WHERE month = DATE '2019-10-01'",
        ["kpi_monthly"])
    add("L1_single_table", "大盘KPI", "双月总计发生了多少次购买事件？",
        "SELECT SUM(purchase_events) AS total_purchases FROM kpi_monthly",
        ["kpi_monthly"])
    add("L1_single_table", "日级大盘", "11月日活用户（DAU）最高的是哪一天，DAU 是多少？",
        "SELECT day, dau FROM kpi_daily WHERE day >= DATE '2019-11-01' ORDER BY dau DESC LIMIT 1",
        ["kpi_daily"])
    add("L1_single_table", "日级大盘", "10月记录购买金额最高的前3天分别是哪几天及对应金额？",
        "SELECT day, ROUND(recorded_amount, 2) AS recorded_amount FROM kpi_daily WHERE day < DATE '2019-11-01' ORDER BY recorded_amount DESC LIMIT 3",
        ["kpi_daily"])
    add("L1_single_table", "日级大盘", "11月平均每日活跃用户数（平均 DAU）是多少？",
        "SELECT ROUND(AVG(dau), 2) AS avg_dau FROM kpi_daily WHERE day >= DATE '2019-11-01'",
        ["kpi_daily"])
    add("L1_single_table", "日级大盘", "双月中有多少天的记录购买金额超过了 1000 万美元？",
        "SELECT COUNT(*) AS days_over_10m FROM kpi_daily WHERE recorded_amount > 10000000",
        ["kpi_daily"])
    add("L1_single_table", "日级大盘", "10月日用户购买率（buyer_rate）最低的一天是哪天？",
        "SELECT day, ROUND(buyer_rate, 6) AS buyer_rate FROM kpi_daily WHERE day < DATE '2019-11-01' ORDER BY buyer_rate ASC LIMIT 1",
        ["kpi_daily"])
    add("L1_single_table", "漏斗", "10月和11月各自的浏览到加购转化率（view_to_cart_pct）是多少？",
        "SELECT month, view_to_cart_pct FROM monthly_funnel ORDER BY month",
        ["monthly_funnel"])
    add("L1_single_table", "漏斗", "11月有效加购会话数最高的3天是哪几天？",
        "SELECT cart_day, carted FROM daily_cart_funnel WHERE month = DATE '2019-11-01' ORDER BY carted DESC LIMIT 3",
        ["daily_cart_funnel"])
    add("L1_single_table", "漏斗", "10月单日加购到购买转化率最高的是哪一天，转化率是多少？",
        "SELECT cart_day, cart_to_buy_pct FROM daily_cart_funnel WHERE month = DATE '2019-10-01' ORDER BY cart_to_buy_pct DESC LIMIT 1",
        ["daily_cart_funnel"])
    add("L1_single_table", "漏斗", "11月有多少天的日加购到购买转化率低于 45%？",
        "SELECT COUNT(*) AS low_days FROM daily_cart_funnel WHERE month = DATE '2019-11-01' AND cart_to_buy_pct < 45",
        ["daily_cart_funnel"])
    add("L1_single_table", "商品品类", "11月消费电子（electronics）品类的总浏览次数和总记录购买金额是多少？",
        "SELECT SUM(views) AS views, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND category = 'electronics'",
        ["product_kpi"])
    add("L1_single_table", "商品品类", "10月记录购买金额排名前5的品类是哪些？",
        "SELECT category, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-10-01' GROUP BY category ORDER BY amount DESC LIMIT 5",
        ["product_kpi"])
    add("L1_single_table", "商品品牌", "11月 apple 品牌的总购买次数和总记录购买金额是多少？",
        "SELECT SUM(purchases) AS purchases, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND brand = 'apple'",
        ["product_kpi"])
    add("L1_single_table", "商品品牌", "11月 samsung 品牌在哪些品类下有销售记录（购买次数 > 0），按金额降序排列？",
        "SELECT category, SUM(purchases) AS purchases, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND brand = 'samsung' AND purchases > 0 GROUP BY category ORDER BY amount DESC",
        ["product_kpi"])
    add("L1_single_table", "商品品牌", "11月家用电器（appliances）品类中记录购买金额前5的品牌是哪些？",
        "SELECT brand, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND category = 'appliances' AND brand <> 'unknown' GROUP BY brand ORDER BY amount DESC LIMIT 5",
        ["product_kpi"])
    add("L1_single_table", "商品价格带", "11月 500+ 价格带的总购买次数和总记录金额是多少？",
        "SELECT SUM(purchases) AS purchases, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND price_band = '500+'",
        ["product_kpi"])
    add("L1_single_table", "商品价格带", "10月各价格带的浏览总数从高到低排序是什么？",
        "SELECT price_band, SUM(views) AS views FROM product_kpi WHERE month = DATE '2019-10-01' GROUP BY price_band ORDER BY views DESC",
        ["product_kpi"])
    add("L1_single_table", "人群分层", "历史买家总人数（segments_summary 汇总）是多少？",
        "SELECT SUM(users) AS total_buyers FROM segments_summary",
        ["segments_summary"])
    add("L1_single_table", "人群分层", "RFM 分群中近期高价值人群（recent_high_value）共有多少人？",
        "SELECT SUM(users) AS users FROM segments_summary WHERE segment = 'recent_high_value'",
        ["segments_summary"])
    add("L1_single_table", "人群分层", "K-means 4 个簇（cluster 0~3）各自包含多少买家？",
        "SELECT cluster, SUM(users) AS users FROM segments_summary GROUP BY cluster ORDER BY cluster",
        ["segments_summary"])
    add("L1_single_table", "人群分层", "中位累计金额（median_amount）最高的 3 个 RFM×K-means 子群是哪些？",
        "SELECT segment, cluster, users, median_amount FROM segments_summary ORDER BY median_amount DESC LIMIT 3",
        ["segments_summary"])
    add("L1_single_table", "模型评估", "查询 LightGBM 模型在测试集上的 ROC-AUC 和 Average Precision。",
        "SELECT ROUND(roc_auc, 4) AS roc_auc, ROUND(average_precision, 4) AS average_precision FROM model_metrics WHERE model = 'lightgbm' AND split = 'test'",
        ["model_metrics"])
    add("L1_single_table", "模型评估", "验证集上 Logistic 回归和 LightGBM 的 Top 10% 提升倍数（top_10pct_lift）分别是多少？",
        "SELECT model, ROUND(top_10pct_lift, 2) AS top_10pct_lift FROM model_metrics WHERE split = 'validation' ORDER BY top_10pct_lift DESC",
        ["model_metrics"])
    add("L1_single_table", "SHAP归因", "按平均绝对 SHAP 值从高到低列出全部 5 个模型特征。",
        "SELECT feature, ROUND(mean_abs_shap, 4) AS mean_abs_shap, ROUND(mean_shap, 4) AS mean_shap FROM lightgbm_shap ORDER BY mean_abs_shap DESC",
        ["lightgbm_shap"])
    add("L1_single_table", "数据质量", "原始清洗日志总共有多少行，购买价格 P99 是多少？",
        "SELECT raw_rows, ROUND(purchase_price_p99, 2) AS purchase_price_p99 FROM cleaning_summary",
        ["cleaning_summary"])
    add("L1_single_table", "数据质量", "10月和11月各自缺失 session_id 的事件行数是多少？",
        "SELECT month, missing_session_id FROM qa_month ORDER BY month",
        ["qa_month"])
    add("L1_single_table", "数据质量", "10月和11月的额外重复匹配购买记录行数分别是多少？",
        "SELECT month, extra_matching_rows FROM purchase_duplicate_audit ORDER BY month",
        ["purchase_duplicate_audit"])
    add("L1_single_table", "留存", "2019-10-01 队列的 D1、D7、D30 留存用户数和留存率分别是多少？",
        "SELECT day_n, retained_users, ROUND(100.0 * retention_rate, 2) AS retention_pct FROM retention WHERE cohort_date = DATE '2019-10-01' ORDER BY day_n",
        ["retention"])

    # ==================== L2: 多表关联、双月环比与占比结构 (30 题) ====================
    add("L2_multi_table", "双月环比", "计算 11 月相比 10 月的记录购买金额环比增长率（%）和月活环比增长率（%）。",
        "SELECT ROUND(100.0 * (MAX(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount END)) / MAX(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount END), 2) AS amount_mom_pct, ROUND(100.0 * (MAX(CASE WHEN month=DATE '2019-11-01' THEN active_users END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN active_users END)) / MAX(CASE WHEN month=DATE '2019-10-01' THEN active_users END), 2) AS mau_mom_pct FROM kpi_monthly",
        ["kpi_monthly"])
    add("L2_multi_table", "双月环比", "11月相比10月每买家记录金额（amount_per_buyer）变动了多少美元，跌幅百分比是多少？",
        "SELECT ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN amount_per_buyer END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN amount_per_buyer END), 2) AS delta_usd, ROUND(100.0 * (MAX(CASE WHEN month=DATE '2019-11-01' THEN amount_per_buyer END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN amount_per_buyer END)) / MAX(CASE WHEN month=DATE '2019-10-01' THEN amount_per_buyer END), 2) AS delta_pct FROM kpi_monthly",
        ["kpi_monthly"])
    add("L2_multi_table", "多表关联", "关联 kpi_monthly 和 monthly_funnel，输出双月各自的月活、记录金额和加购到购买转化率。",
        "SELECT k.month, k.active_users, ROUND(k.recorded_amount, 2) AS recorded_amount, f.cart_to_buy_pct FROM kpi_monthly k JOIN monthly_funnel f ON k.month = f.month ORDER BY k.month",
        ["kpi_monthly", "monthly_funnel"])
    add("L2_multi_table", "多表关联", "关联 kpi_daily 和 daily_cart_funnel，查出 11 月记录购买金额最高的 5 天对应的加购到购买转化率。",
        "SELECT k.day, ROUND(k.recorded_amount, 2) AS recorded_amount, f.cart_to_buy_pct FROM kpi_daily k JOIN daily_cart_funnel f ON k.day = f.cart_day WHERE k.day >= DATE '2019-11-01' ORDER BY k.recorded_amount DESC LIMIT 5",
        ["kpi_daily", "daily_cart_funnel"])
    add("L2_multi_table", "多表关联", "关联 kpi_daily 和 daily_cart_funnel，找出 11 月 DAU 超过 30 万且加购转化率低于 45% 的所有日期。",
        "SELECT k.day, k.dau, f.cart_to_buy_pct FROM kpi_daily k JOIN daily_cart_funnel f ON k.day = f.cart_day WHERE k.day >= DATE '2019-11-01' AND k.dau > 300000 AND f.cart_to_buy_pct < 45 ORDER BY k.day",
        ["kpi_daily", "daily_cart_funnel"])
    add("L2_multi_table", "品类占比", "11月消费电子（electronics）记录购买金额占 11 月全品类总金额的百分比是多少？",
        "SELECT ROUND(100.0 * SUM(CASE WHEN category='electronics' THEN recorded_amount ELSE 0 END) / SUM(recorded_amount), 2) AS electronics_share_pct FROM product_kpi WHERE month = DATE '2019-11-01'",
        ["product_kpi"])
    add("L2_multi_table", "品类环比", "对比 10 月和 11 月前 5 大主力品类的记录金额和环比增长率。",
        "WITH m AS (SELECT category, SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END) AS oct_amt, SUM(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount ELSE 0 END) AS nov_amt FROM product_kpi GROUP BY category) SELECT category, ROUND(oct_amt, 2) AS oct_amt, ROUND(nov_amt, 2) AS nov_amt, ROUND(100.0 * (nov_amt - oct_amt) / NULLIF(oct_amt, 0), 2) AS mom_pct FROM m ORDER BY nov_amt DESC LIMIT 5",
        ["product_kpi"])
    add("L2_multi_table", "价格带占比", "计算 11 月各价格带的记录购买金额占比和购买笔数占比。",
        "WITH p AS (SELECT price_band, SUM(purchases) AS buys, SUM(recorded_amount) AS amt FROM product_kpi WHERE month = DATE '2019-11-01' GROUP BY price_band) SELECT price_band, ROUND(100.0 * amt / SUM(amt) OVER (), 2) AS amt_share_pct, ROUND(100.0 * buys / SUM(buys) OVER (), 2) AS buy_share_pct FROM p ORDER BY amt DESC",
        ["product_kpi"])
    add("L2_multi_table", "价格带环比", "11月相比10月，哪个价格带的记录购买金额净增量（美元）最大？",
        "SELECT price_band, ROUND(SUM(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount ELSE 0 END) - SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END), 2) AS delta_amt FROM product_kpi GROUP BY price_band ORDER BY delta_amt DESC LIMIT 1",
        ["product_kpi"])
    add("L2_multi_table", "品牌占比", "11月消费电子（electronics）品类中，apple 和 samsung 两家合计占该品类总金额的百分比是多少？",
        "SELECT ROUND(100.0 * SUM(CASE WHEN brand IN ('apple','samsung') THEN recorded_amount ELSE 0 END) / SUM(recorded_amount), 2) AS top2_share_pct FROM product_kpi WHERE month = DATE '2019-11-01' AND category = 'electronics'",
        ["product_kpi"])
    add("L2_multi_table", "品牌环比", "比较 apple、samsung、xiaomi 三个品牌在 10 月和 11 月的总记录购买金额和环比增速。",
        "SELECT brand, ROUND(SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END), 2) AS oct_amt, ROUND(SUM(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount ELSE 0 END), 2) AS nov_amt, ROUND(100.0 * (SUM(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount ELSE 0 END) - SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END)) / NULLIF(SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END), 0), 2) AS mom_pct FROM product_kpi WHERE brand IN ('apple','samsung','xiaomi') GROUP BY brand ORDER BY nov_amt DESC",
        ["product_kpi"])
    add("L2_multi_table", "品牌转化", "11月购买次数超过 10,000 次的品牌中，浏览到购买转化率（purchases/views）最高的前5个品牌是谁？",
        "SELECT brand, SUM(views) AS views, SUM(purchases) AS purchases, ROUND(100.0 * SUM(purchases) / NULLIF(SUM(views), 0), 2) AS view_to_buy_pct FROM product_kpi WHERE month = DATE '2019-11-01' AND brand <> 'unknown' GROUP BY brand HAVING SUM(purchases) > 10000 ORDER BY view_to_buy_pct DESC LIMIT 5",
        ["product_kpi"])
    add("L2_multi_table", "品类转化", "11月各品类中，浏览到加购率（carts/views）最高的前5个品类是哪些？",
        "SELECT category, ROUND(100.0 * SUM(carts) / NULLIF(SUM(views), 0), 2) AS view_to_cart_pct FROM product_kpi WHERE month = DATE '2019-11-01' GROUP BY category ORDER BY view_to_cart_pct DESC LIMIT 5",
        ["product_kpi"])
    add("L2_multi_table", "人群结构", "计算 RFM 三类运营人群（recent_high_value, potential, dormant_30d）的人数及占总买家的比例。",
        "WITH s AS (SELECT segment, SUM(users) AS users FROM segments_summary GROUP BY segment) SELECT segment, users, ROUND(100.0 * users / SUM(users) OVER (), 2) AS share_pct FROM s ORDER BY users DESC",
        ["segments_summary"])
    add("L2_multi_table", "人群结构", "在 30 日沉睡人群（dormant_30d）中，各个 cluster 的人数占比和中位累计金额分别是多少？",
        "SELECT cluster, users, ROUND(100.0 * users / SUM(users) OVER (), 2) AS share_pct, median_amount FROM segments_summary WHERE segment = 'dormant_30d' ORDER BY median_amount DESC",
        ["segments_summary"])
    add("L2_multi_table", "人群结构", "计算三类 RFM 人群按人数加权后的平均中位近度（days）和平均中位累计金额。",
        "SELECT segment, ROUND(SUM(users * median_recency_days) / SUM(users), 2) AS weighted_recency, ROUND(SUM(users * median_amount) / SUM(users), 2) AS weighted_amount FROM segments_summary GROUP BY segment ORDER BY weighted_amount DESC",
        ["segments_summary"])
    add("L2_multi_table", "多表对账", "关联 qa_month 和 kpi_monthly，对比双月总购买事件数是否完全一致。",
        "SELECT q.month, q.purchase_events AS qa_purchases, k.purchase_events AS kpi_purchases, q.purchase_events - k.purchase_events AS diff FROM qa_month q JOIN kpi_monthly k ON q.month = k.month ORDER BY q.month",
        ["qa_month", "kpi_monthly"])
    add("L2_multi_table", "多表对账", "关联 purchase_duplicate_audit 和 kpi_monthly，计算双月去重后金额与全量金额的差异百分比。",
        "SELECT d.month, ROUND(d.amount_all_rows - d.amount_one_per_match, 2) AS diff_usd, ROUND(100.0 * (d.amount_all_rows - d.amount_one_per_match) / d.amount_all_rows, 4) AS diff_pct FROM purchase_duplicate_audit d JOIN kpi_monthly k ON d.month = k.month ORDER BY d.month",
        ["purchase_duplicate_audit", "kpi_monthly"])
    add("L2_multi_table", "多表关联", "关联 kpi_daily 和 daily_anomaly，查看 11/14 至 11/17 四天每天的 DAU、加购事件数和购买事件数。",
        "SELECT a.event_day, k.dau, a.cart_events, a.purchase_events FROM daily_anomaly a JOIN kpi_daily k ON a.event_day = k.day ORDER BY a.event_day",
        ["daily_anomaly", "kpi_daily"])
    add("L2_multi_table", "多表关联", "关联 retention 和 kpi_daily，查出 10 月 DAU 最高的 5 天对应的次日留存率（D1）。",
        "SELECT k.day, k.dau, ROUND(100.0 * r.retention_rate, 2) AS d1_pct FROM kpi_daily k JOIN retention r ON k.day = r.cohort_date WHERE k.day < DATE '2019-11-01' AND r.day_n = 1 AND r.observable = TRUE ORDER BY k.dau DESC LIMIT 5",
        ["kpi_daily", "retention"])
    add("L2_multi_table", "时间聚合", "按星期几（周日0~周六6）统计 10 月日均记录购买金额和日均 DAU。",
        "SELECT EXTRACT(DOW FROM day) AS dow, ROUND(AVG(recorded_amount), 2) AS avg_amount, ROUND(AVG(dau), 0) AS avg_dau FROM kpi_daily WHERE day < DATE '2019-11-01' GROUP BY dow ORDER BY dow",
        ["kpi_daily"])
    add("L2_multi_table", "时间聚合", "按 UTC 小时（0~23）统计 10 月全月各小时的累计购买事件数，找出购买最旺盛的前3个小时。",
        "SELECT EXTRACT(HOUR FROM hour_utc) AS hr, SUM(purchase_events) AS purchases FROM hourly_events WHERE hour_utc < TIMESTAMP '2019-11-01 00:00:00' GROUP BY hr ORDER BY purchases DESC LIMIT 3",
        ["hourly_events"])
    add("L2_multi_table", "模型对比", "在验证集上，LightGBM 相比 Logistic 回归在 ROC-AUC 和 Average Precision 上分别提升了多少？",
        "SELECT ROUND(MAX(CASE WHEN model='lightgbm' THEN roc_auc END) - MAX(CASE WHEN model='logistic' THEN roc_auc END), 4) AS auc_gain, ROUND(MAX(CASE WHEN model='lightgbm' THEN average_precision END) - MAX(CASE WHEN model='logistic' THEN average_precision END), 4) AS ap_gain FROM model_metrics WHERE split = 'validation'",
        ["model_metrics"])
    add("L2_multi_table", "SHAP占比", "计算每个特征的 mean_abs_shap 占全部 5 个特征总重要性的百分比。",
        "SELECT feature, ROUND(100.0 * mean_abs_shap / SUM(mean_abs_shap) OVER (), 2) AS importance_pct FROM lightgbm_shap ORDER BY importance_pct DESC",
        ["lightgbm_shap"])
    add("L2_multi_table", "价格带品牌", "11月 500+ 高客单价格带中，金额排名前5的品牌是哪些？",
        "SELECT brand, ROUND(SUM(recorded_amount), 2) AS amount, SUM(purchases) AS purchases FROM product_kpi WHERE month = DATE '2019-11-01' AND price_band = '500+' AND brand <> 'unknown' GROUP BY brand ORDER BY amount DESC LIMIT 5",
        ["product_kpi"])
    add("L2_multi_table", "价格带品类", "11月电脑办公（computers）品类在各价格带的记录购买金额占比是多少？",
        "WITH c AS (SELECT price_band, SUM(recorded_amount) AS amt FROM product_kpi WHERE month = DATE '2019-11-01' AND category = 'computers' GROUP BY price_band) SELECT price_band, ROUND(amt, 2) AS amount, ROUND(100.0 * amt / SUM(amt) OVER (), 2) AS share_pct FROM c ORDER BY amt DESC",
        ["product_kpi"])
    add("L2_multi_table", "漏斗对比", "比较 10 月和 11 月浏览到购买转化率（view_to_buy_pct）的变化（百分点）。",
        "SELECT ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN view_to_buy_pct END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN view_to_buy_pct END), 2) AS delta_pp FROM monthly_funnel",
        ["monthly_funnel"])
    add("L2_multi_table", "数据质量", "计算全量 1.1 亿条事件中，品类缺失率和品牌缺失率各占多少百分比？",
        "SELECT ROUND(100.0 * missing_category / raw_rows, 2) AS cat_missing_pct, ROUND(100.0 * missing_brand / raw_rows, 2) AS brand_missing_pct FROM cleaning_summary",
        ["cleaning_summary"])
    add("L2_multi_table", "数据质量", "统计双月总浏览事件、总加购事件、总购买事件以及加购事件占总事件的比例。",
        "SELECT SUM(view_events) AS views, SUM(cart_events) AS carts, SUM(purchase_events) AS purchases, ROUND(100.0 * SUM(cart_events) / SUM(event_rows), 2) AS cart_event_pct FROM qa_month",
        ["qa_month"])
    add("L2_multi_table", "大盘拆解", "11月记录购买金额较10月增长的净额中，月活拉动（traffic_effect）占总净增长（actual_change）的百分比是多少？",
        "SELECT ROUND(100.0 * traffic_effect / actual_change, 2) AS traffic_share_pct FROM amount_bridge",
        ["amount_bridge"])

    # ==================== L3: 复杂业务口径与幻觉陷阱 (30 题) ====================
    add("L3_metric_pitfall", "口径辨析", "11月同会话有序加购到购买转化率（原始全量）和用户级购买率（buyer_rate）分别是多少（均以百分数表示）？",
        "SELECT f.cart_to_buy_pct, ROUND(100.0 * k.buyer_rate, 2) AS buyer_rate_pct FROM monthly_funnel f JOIN kpi_monthly k ON f.month = k.month WHERE f.month = DATE '2019-11-01'",
        ["monthly_funnel", "kpi_monthly"], "区分会话级加购转化率与用户级购买率")
    add("L3_metric_pitfall", "剔除空窗", "剔除 11/14 至 11/17 采集空窗队列后，11 月真实加购到购买转化率是多少？较未剔除前提升了多少个百分点？",
        "SELECT MAX(CASE WHEN scope='nov_exclude_14_17' THEN cart_to_buy_pct END) AS clean_pct, ROUND(MAX(CASE WHEN scope='nov_exclude_14_17' THEN cart_to_buy_pct END) - MAX(CASE WHEN scope='nov_full' THEN cart_to_buy_pct END), 2) AS lift_pp FROM sensitivity",
        ["sensitivity"], "使用 sensitivity 口径")
    add("L3_metric_pitfall", "剔除空窗", "剔除 11/14 至 11/17 采集空窗后，11 月加购转化率相比 10 月基期仍存在多少个百分点的真实流失？",
        "SELECT ROUND(MAX(CASE WHEN scope='nov_exclude_14_17' THEN cart_to_buy_pct END) - MAX(CASE WHEN scope='oct_full' THEN cart_to_buy_pct END), 2) AS real_loss_pp FROM sensitivity",
        ["sensitivity"], "真实流失口径")
    add("L3_metric_pitfall", "加权转化", "从 daily_cart_funnel 计算 11 月上半月（11/01 至 11/13）的总体加权加购到购买转化率。",
        "SELECT ROUND(100.0 * SUM(purchased) / SUM(carted), 2) AS weighted_pct FROM daily_cart_funnel WHERE cart_day BETWEEN DATE '2019-11-01' AND DATE '2019-11-13'",
        ["daily_cart_funnel"], "禁止直接 AVG(cart_to_buy_pct)")
    add("L3_metric_pitfall", "加权转化", "从 daily_cart_funnel 计算 11 月下半月（11/18 至 11/30）的总体加权加购到购买转化率。",
        "SELECT ROUND(100.0 * SUM(purchased) / SUM(carted), 2) AS weighted_pct FROM daily_cart_funnel WHERE cart_day BETWEEN DATE '2019-11-18' AND DATE '2019-11-30'",
        ["daily_cart_funnel"], "禁止直接 AVG(cart_to_buy_pct)")
    add("L3_metric_pitfall", "加权转化", "对比 11 月正常样本周（2019-11-04 至 2019-11-10）与异常四天（2019-11-14 至 2019-11-17）的加权加购转化率。",
        "SELECT CASE WHEN cart_day BETWEEN DATE '2019-11-04' AND DATE '2019-11-10' THEN 'normal_week' ELSE 'anomaly_4d' END AS period, ROUND(100.0 * SUM(purchased) / SUM(carted), 2) AS weighted_pct FROM daily_cart_funnel WHERE cart_day BETWEEN DATE '2019-11-04' AND DATE '2019-11-10' OR cart_day BETWEEN DATE '2019-11-14' AND DATE '2019-11-17' GROUP BY period ORDER BY period",
        ["daily_cart_funnel"], "多日加权转化口径")
    add("L3_metric_pitfall", "留存口径", "统计所有完整可观测队列的 D1、D7、D30 加权留存率（%）及可观测队列数。",
        "SELECT day_n, COUNT(*) AS cohorts, ROUND(100.0 * SUM(retained_users) / SUM(cohort_users), 2) AS weighted_ret_pct FROM retention WHERE observable = TRUE GROUP BY day_n ORDER BY day_n",
        ["retention"], "必须过滤 observable = TRUE 且加权求和")
    add("L3_metric_pitfall", "留存口径", "分别计算 10 月队列和 11 月队列的可观测次日留存率（D1 加权留存率）。",
        "SELECT DATE_TRUNC('month', cohort_date)::DATE AS cohort_month, ROUND(100.0 * SUM(retained_users) / SUM(cohort_users), 2) AS d1_weighted_pct FROM retention WHERE day_n = 1 AND observable = TRUE GROUP BY cohort_month ORDER BY cohort_month",
        ["retention"], "过滤 observable = TRUE 并按月加权")
    add("L3_metric_pitfall", "留存口径", "有多少个队列的 D30 留存率因右截断不可观测（observable = FALSE）？",
        "SELECT COUNT(*) AS unobservable_d30 FROM retention WHERE day_n = 30 AND observable = FALSE",
        ["retention"], "右截断不可观测队列口径")
    add("L3_metric_pitfall", "留存口径", "10 月队列中可观测 D7 留存率最高的是哪一天，留存率是多少（%）？",
        "SELECT cohort_date, ROUND(100.0 * retention_rate, 2) AS d7_pct FROM retention WHERE day_n = 7 AND observable = TRUE AND cohort_date < DATE '2019-11-01' ORDER BY retention_rate DESC LIMIT 1",
        ["retention"], "过滤 observable = TRUE")
    add("L3_metric_pitfall", "留存口径", "11 月队列中可观测 D7 加权留存率是多少（%）？",
        "SELECT ROUND(100.0 * SUM(retained_users) / SUM(cohort_users), 2) AS nov_d7_pct FROM retention WHERE day_n = 7 AND observable = TRUE AND cohort_date >= DATE '2019-11-01'",
        ["retention"], "过滤 observable = TRUE")
    add("L3_metric_pitfall", "零购买定义", "统计整个双月所有“有加购、零购买”小时的总数和累计加购事件数。",
        "SELECT COUNT(*) AS zero_buy_hours, SUM(cart_events) AS cart_events FROM hourly_events WHERE cart_events > 0 AND purchase_events = 0",
        ["hourly_events"], "必须同时满足 cart_events > 0 AND purchase_events = 0")
    add("L3_metric_pitfall", "零购买定义", "按日期统计 11 月每天出现“有加购、零购买”的小时数。",
        "SELECT CAST(hour_utc AS DATE) AS day, COUNT(*) AS zero_hours, SUM(cart_events) AS affected_carts FROM hourly_events WHERE cart_events > 0 AND purchase_events = 0 GROUP BY day ORDER BY day",
        ["hourly_events"], "零购买口径")
    add("L3_metric_pitfall", "零购买定义", "10 月是否存在任何“有加购、零购买”的异常小时？返回小时数。",
        "SELECT COUNT(*) AS oct_zero_hours FROM hourly_events WHERE hour_utc < TIMESTAMP '2019-11-01 00:00:00' AND cart_events > 0 AND purchase_events = 0",
        ["hourly_events"], "验证 10 月无零购买空窗")
    add("L3_metric_pitfall", "顺序替换法", "从 amount_bridge 查询 11 月金额增长的顺序替换法三因子贡献及残差。",
        "SELECT ROUND(traffic_effect, 2) AS traffic_effect, ROUND(conversion_effect, 2) AS conversion_effect, ROUND(spend_effect, 2) AS spend_effect, ROUND(residual, 6) AS residual FROM amount_bridge",
        ["amount_bridge"], "直接查 amount_bridge")
    add("L3_metric_pitfall", "月份过滤", "统计 11 月（不含 10 月）各价格带的记录购买金额，按金额降序排列。",
        "SELECT price_band, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' GROUP BY price_band ORDER BY amount DESC",
        ["product_kpi"], "必须过滤 11 月，避免双月混加")
    add("L3_metric_pitfall", "大小写口径", "查询 11 月 Apple、Samsung、Huawei 三个品牌的购买次数和记录金额。",
        "SELECT brand, SUM(purchases) AS purchases, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND brand IN ('apple','samsung','huawei') GROUP BY brand ORDER BY amount DESC",
        ["product_kpi"], "品牌名在库中均为小写")
    add("L3_metric_pitfall", "未归类过滤", "11 月剔除 unknown 品牌后，记录购买金额排名前 5 的品牌是哪些？",
        "SELECT brand, ROUND(SUM(recorded_amount), 2) AS amount FROM product_kpi WHERE month = DATE '2019-11-01' AND brand <> 'unknown' GROUP BY brand ORDER BY amount DESC LIMIT 5",
        ["product_kpi"], "排除 unknown 品牌")
    add("L3_metric_pitfall", "未归类占比", "11 月品类为 unknown 的记录购买金额占 11 月总金额的百分比是多少？",
        "SELECT ROUND(100.0 * SUM(CASE WHEN category='unknown' THEN recorded_amount ELSE 0 END) / SUM(recorded_amount), 2) AS unknown_cat_pct FROM product_kpi WHERE month = DATE '2019-11-01'",
        ["product_kpi"], "unknown 品类占比")
    add("L3_metric_pitfall", "分母一致性", "核对 daily_cart_funnel 按月加总后的 carted 和 purchased 是否与 monthly_funnel 完全相等。",
        "SELECT d.month, SUM(d.carted) - m.carted AS cart_diff, SUM(d.purchased) - m.purchased AS buy_diff FROM daily_cart_funnel d JOIN monthly_funnel m ON d.month = m.month GROUP BY d.month, m.carted, m.purchased ORDER BY d.month",
        ["daily_cart_funnel", "monthly_funnel"], "日月口径对账")
    add("L3_metric_pitfall", "排除会话占比", "11/14 至 11/17 四天被剔除的有效加购会话占 11 月全月有效加购会话的百分比是多少？",
        "SELECT ROUND(100.0 * (MAX(CASE WHEN scope='nov_full' THEN carted END) - MAX(CASE WHEN scope='nov_exclude_14_17' THEN carted END)) / MAX(CASE WHEN scope='nov_full' THEN carted END), 2) AS excluded_cart_share_pct FROM sensitivity",
        ["sensitivity"], "剔除会话占比")
    add("L3_metric_pitfall", "测试集口径", "LightGBM 测试集前 10% 高分用户的购买率（%）相比测试集总体基线购买率（%）高出多少个百分点？",
        "SELECT ROUND(100.0 * top_10pct_buy_rate, 2) AS top10_pct, ROUND(100.0 * base_rate, 2) AS base_pct, ROUND(100.0 * (top_10pct_buy_rate - base_rate), 2) AS diff_pp FROM model_metrics WHERE model = 'lightgbm' AND split = 'test'",
        ["model_metrics"], "区分 test 与 validation，小数转百分数")
    add("L3_metric_pitfall", "客单价口径", "11 月单笔购买事件平均金额（amount_per_purchase_event）与每买家平均金额（amount_per_buyer）分别是多少？",
        "SELECT ROUND(amount_per_purchase_event, 2) AS per_order, ROUND(amount_per_buyer, 2) AS per_buyer FROM kpi_monthly WHERE month = DATE '2019-11-01'",
        ["kpi_monthly"], "区分单笔金额与单客累计金额")
    add("L3_metric_pitfall", "人均频次", "计算 10 月和 11 月平均每位买家的购买事件次数（purchase_events / buyers）。",
        "SELECT month, ROUND(1.0 * purchase_events / buyers, 3) AS orders_per_buyer FROM kpi_monthly ORDER BY month",
        ["kpi_monthly"], "人均购买频次")
    add("L3_metric_pitfall", "加权客单", "从 kpi_daily 计算 11 月剔除 11/14–17 后的加权每买家金额（SUM(recorded_amount)/SUM(buyers)）。",
        "SELECT ROUND(SUM(recorded_amount) / SUM(buyers), 2) AS clean_amt_per_buyer FROM kpi_daily WHERE day >= DATE '2019-11-01' AND day NOT BETWEEN DATE '2019-11-14' AND DATE '2019-11-17'",
        ["kpi_daily"], "加权客单非简单平均")
    add("L3_metric_pitfall", "高价值阈值", "查询近期高价值人群（recent_high_value）中人数最多的 K-means 簇及其画像指标。",
        "SELECT cluster, users, median_recency_days, median_purchase_days, median_amount FROM segments_summary WHERE segment = 'recent_high_value' ORDER BY users DESC LIMIT 1",
        ["segments_summary"], "按子簇精确查询")
    add("L3_metric_pitfall", "特征方向", "列出 lightgbm_shap 中均值 SHAP（mean_shap）为负向的所有特征。",
        "SELECT feature, ROUND(mean_abs_shap, 4) AS mean_abs_shap, ROUND(mean_shap, 4) AS mean_shap FROM lightgbm_shap WHERE mean_shap < 0 ORDER BY mean_abs_shap DESC",
        ["lightgbm_shap"], "区分 mean_abs_shap 与 mean_shap 方向")
    add("L3_metric_pitfall", "价格带转化", "11 月哪个价格带的浏览到购买转化率（SUM(purchases)/SUM(views)）最高？",
        "SELECT price_band, ROUND(100.0 * SUM(purchases) / NULLIF(SUM(views), 0), 2) AS v2b_pct FROM product_kpi WHERE month = DATE '2019-11-01' GROUP BY price_band ORDER BY v2b_pct DESC LIMIT 1",
        ["product_kpi"], "加权转化率")
    add("L3_metric_pitfall", "去重影响", "10 月和 11 月重复购买审计中，去重后的总购买金额合计是多少？",
        "SELECT ROUND(SUM(amount_one_per_match), 2) AS total_dedup_amount FROM purchase_duplicate_audit",
        ["purchase_duplicate_audit"], "使用 amount_one_per_match")
    add("L3_metric_pitfall", "日级对比", "11 月 15 日当天的浏览事件、加购事件和购买事件分别是多少？",
        "SELECT event_day, view_events, cart_events, purchase_events FROM daily_anomaly WHERE event_day = DATE '2019-11-15'",
        ["daily_anomaly"], "定位 11/15 全天零购买")

    # ==================== L4: 异动诊断、窗口定位与策略归因 (30 题) ====================
    add("L4_diagnosis_attribution", "连续窗口识别", "用 SQL 窗口函数识别所有连续零购买采集空窗的起止时间、持续小时数和受影响加购事件数。",
        "WITH z AS (SELECT hour_utc, cart_events, hour_utc - INTERVAL '1 hour' * ROW_NUMBER() OVER (ORDER BY hour_utc) AS grp FROM hourly_events WHERE cart_events > 0 AND purchase_events = 0) SELECT MIN(hour_utc) AS start_utc, MAX(hour_utc) + INTERVAL '1 hour' AS end_utc, COUNT(*) AS duration_hours, SUM(cart_events) AS cart_events FROM z GROUP BY grp ORDER BY duration_hours DESC",
        ["hourly_events"], "gaps-and-islands 连续窗口")
    add("L4_diagnosis_attribution", "异动定位", "找出 11 月加购转化率最低的 5 天，并展示其较 10 月全月基期（50.67%）的百分点差值。",
        "SELECT d.cart_day, d.carted, d.purchased, d.cart_to_buy_pct, ROUND(d.cart_to_buy_pct - (SELECT cart_to_buy_pct FROM sensitivity WHERE scope='oct_full'), 2) AS diff_vs_oct FROM daily_cart_funnel d WHERE d.month = DATE '2019-11-01' ORDER BY d.cart_to_buy_pct ASC LIMIT 5",
        ["daily_cart_funnel", "sensitivity"])
    add("L4_diagnosis_attribution", "敏感性模拟", "如果只排除 2019-11-15 单日（而不是 11/14–17 四天），11 月加权加购到购买转化率会是多少？",
        "SELECT ROUND(100.0 * SUM(purchased) / SUM(carted), 2) AS excl_15_only_pct FROM daily_cart_funnel WHERE month = DATE '2019-11-01' AND cart_day <> DATE '2019-11-15'",
        ["daily_cart_funnel"])
    add("L4_diagnosis_attribution", "敏感性模拟", "对比 11 月全月、仅剔除 11/15、以及剔除 11/14–17 三种口径下的加购转化率。",
        "SELECT 'nov_full' AS scope, ROUND(100.0 * SUM(purchased) / SUM(carted), 2) AS pct FROM daily_cart_funnel WHERE month = DATE '2019-11-01' UNION ALL SELECT 'excl_11_15', ROUND(100.0 * SUM(purchased) / SUM(carted), 2) FROM daily_cart_funnel WHERE month = DATE '2019-11-01' AND cart_day <> DATE '2019-11-15' UNION ALL SELECT 'excl_11_14_17', ROUND(100.0 * SUM(purchased) / SUM(carted), 2) FROM daily_cart_funnel WHERE month = DATE '2019-11-01' AND cart_day NOT BETWEEN DATE '2019-11-14' AND DATE '2019-11-17'",
        ["daily_cart_funnel"])
    add("L4_diagnosis_attribution", "故障影响", "在 11/14 至 11/17 四天中，每天的加购事件与购买事件之比（cart_events / NULLIF(purchase_events,0)）是多少？",
        "SELECT event_day, cart_events, purchase_events, ROUND(1.0 * cart_events / NULLIF(purchase_events, 0), 2) AS cart_to_buy_ratio FROM daily_anomaly ORDER BY event_day",
        ["daily_anomaly"])
    add("L4_diagnosis_attribution", "故障恢复", "查询 2019-11-16 当天购买记录恢复后的首个非零购买 UTC 小时及其购买事件数。",
        "SELECT hour_utc, cart_events, purchase_events FROM hourly_events WHERE CAST(hour_utc AS DATE) = DATE '2019-11-16' AND purchase_events > 0 ORDER BY hour_utc ASC LIMIT 1",
        ["hourly_events"])
    add("L4_diagnosis_attribution", "故障恢复", "查询 2019-11-17 第二段零购买窗口恢复后的首个非零购买 UTC 小时。",
        "SELECT hour_utc, cart_events, purchase_events FROM hourly_events WHERE CAST(hour_utc AS DATE) = DATE '2019-11-17' AND purchase_events > 0 ORDER BY hour_utc ASC LIMIT 1",
        ["hourly_events"])
    add("L4_diagnosis_attribution", "大促峰值", "找出 11 月 17 日大促当天购买事件数最高的前 3 个 UTC 小时。",
        "SELECT hour_utc, cart_events, purchase_events FROM hourly_events WHERE CAST(hour_utc AS DATE) = DATE '2019-11-17' ORDER BY purchase_events DESC LIMIT 3",
        ["hourly_events"])
    add("L4_diagnosis_attribution", "留存波动", "找出 10 月所有队列中次日留存（D1）最高的 3 天和最低的 3 天。",
        "WITH top3 AS (SELECT 'top' AS grp, cohort_date, ROUND(100.0 * retention_rate, 2) AS d1_pct FROM retention WHERE day_n = 1 AND observable = TRUE AND cohort_date < DATE '2019-11-01' ORDER BY retention_rate DESC LIMIT 3), bot3 AS (SELECT 'bottom' AS grp, cohort_date, ROUND(100.0 * retention_rate, 2) AS d1_pct FROM retention WHERE day_n = 1 AND observable = TRUE AND cohort_date < DATE '2019-11-01' ORDER BY retention_rate ASC LIMIT 3) SELECT * FROM top3 UNION ALL SELECT * FROM bot3",
        ["retention"])
    add("L4_diagnosis_attribution", "留存衰减", "计算双月可观测队列从 D1 到 D7 以及从 D7 到 D30 的加权留存衰减百分点。",
        "WITH w AS (SELECT day_n, 100.0 * SUM(retained_users) / SUM(cohort_users) AS ret FROM retention WHERE observable = TRUE GROUP BY day_n) SELECT ROUND(MAX(CASE WHEN day_n=7 THEN ret END) - MAX(CASE WHEN day_n=1 THEN ret END), 2) AS d1_to_d7_pp, ROUND(MAX(CASE WHEN day_n=30 THEN ret END) - MAX(CASE WHEN day_n=7 THEN ret END), 2) AS d7_to_d30_pp FROM w",
        ["retention"])
    add("L4_diagnosis_attribution", "人群策略", "找出中位累计金额超过 1000 美元的所有 RFM×K-means 子群及其合计覆盖人数。",
        "SELECT segment, cluster, users, median_recency_days, median_amount FROM segments_summary WHERE median_amount > 1000 ORDER BY median_amount DESC",
        ["segments_summary"])
    add("L4_diagnosis_attribution", "人群策略", "在 30 日沉睡人群（dormant_30d）中，定位高价值唤醒优先簇（median_amount 最高），列出其人数和占沉睡总人数的比例。",
        "WITH d AS (SELECT cluster, users, median_amount, SUM(users) OVER () AS tot FROM segments_summary WHERE segment = 'dormant_30d') SELECT cluster, users, ROUND(100.0 * users / tot, 2) AS share_of_dormant_pct, median_amount FROM d ORDER BY median_amount DESC LIMIT 1",
        ["segments_summary"])
    add("L4_diagnosis_attribution", "人群策略", "在潜力人群（potential）中，找出最近活跃（median_recency_days <= 7）的子簇人数及占比。",
        "WITH p AS (SELECT cluster, users, median_recency_days, median_amount, SUM(users) OVER () AS tot FROM segments_summary WHERE segment = 'potential') SELECT cluster, users, ROUND(100.0 * users / tot, 2) AS share_pct, median_recency_days, median_amount FROM p WHERE median_recency_days <= 7",
        ["segments_summary"])
    add("L4_diagnosis_attribution", "品类增长归因", "11月全平台记录购买金额净增长中，各个品类的净增量排名第 1 到第 5 分别是谁，各占总增量的百分比是多少？",
        "WITH d AS (SELECT category, SUM(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount ELSE 0 END) - SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END) AS delta FROM product_kpi GROUP BY category) SELECT category, ROUND(delta, 2) AS delta_amt, ROUND(100.0 * delta / SUM(delta) OVER (), 2) AS share_of_growth_pct FROM d ORDER BY delta DESC LIMIT 5",
        ["product_kpi"])
    add("L4_diagnosis_attribution", "品牌增长归因", "11月消费电子（electronics）金额净增量最大的前 5 个品牌是谁？",
        "SELECT brand, ROUND(SUM(CASE WHEN month=DATE '2019-11-01' THEN recorded_amount ELSE 0 END) - SUM(CASE WHEN month=DATE '2019-10-01' THEN recorded_amount ELSE 0 END), 2) AS delta_amt FROM product_kpi WHERE category = 'electronics' AND brand <> 'unknown' GROUP BY brand ORDER BY delta_amt DESC LIMIT 5",
        ["product_kpi"])
    add("L4_diagnosis_attribution", "价格带变化", "对比 10 月和 11 月 500+ 高客单价格带占大盘总金额的占比变化（百分点）。",
        "WITH s AS (SELECT month, 100.0 * SUM(CASE WHEN price_band='500+' THEN recorded_amount ELSE 0 END) / SUM(recorded_amount) AS share FROM product_kpi GROUP BY month) SELECT ROUND(MAX(CASE WHEN month=DATE '2019-10-01' THEN share END), 2) AS oct_share_pct, ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN share END), 2) AS nov_share_pct, ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN share END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN share END), 2) AS diff_pp FROM s",
        ["product_kpi"])
    add("L4_diagnosis_attribution", "大盘波动", "计算 11 月 17 日大促当天的记录购买金额是 11 月其余 29 天日均金额的多少倍？",
        "SELECT ROUND(MAX(CASE WHEN day=DATE '2019-11-17' THEN recorded_amount END) / AVG(CASE WHEN day<>DATE '2019-11-17' THEN recorded_amount END), 2) AS peak_multiple FROM kpi_daily WHERE day >= DATE '2019-11-01'",
        ["kpi_daily"])
    add("L4_diagnosis_attribution", "大盘波动", "统计 11 月 15 日到 11 月 17 日这三天合计贡献了 11 月全月记录购买金额的多少百分比？",
        "SELECT ROUND(100.0 * SUM(CASE WHEN day BETWEEN DATE '2019-11-15' AND DATE '2019-11-17' THEN recorded_amount ELSE 0 END) / SUM(recorded_amount), 2) AS promo_3d_share_pct FROM kpi_daily WHERE day >= DATE '2019-11-01'",
        ["kpi_daily"])
    add("L4_diagnosis_attribution", "高意愿测算", "根据 LightGBM 测试集指标，估算前 10% 高意愿人群（users*0.1）中预计 7 日内会发生购买的用户数。",
        "SELECT ROUND(users * 0.10, 0) AS top10_users, ROUND(users * 0.10 * top_10pct_buy_rate, 0) AS expected_buyers FROM model_metrics WHERE model = 'lightgbm' AND split = 'test'",
        ["model_metrics"])
    add("L4_diagnosis_attribution", "SHAP归因", "近 14 日浏览（views_14d）和距上次活跃天数（days_since_active）两个特征合计占全部 5 个特征 SHAP 总重要性的百分比是多少？",
        "SELECT ROUND(100.0 * SUM(CASE WHEN feature IN ('views_14d','days_since_active') THEN mean_abs_shap ELSE 0 END) / SUM(mean_abs_shap), 2) AS top2_shap_pct FROM lightgbm_shap",
        ["lightgbm_shap"])
    add("L4_diagnosis_attribution", "加购暴增诊断", "对比 10 月和 11 月浏览到加购转化率的变化，以及 11 月日均加购会话数较 10 月增长了多少倍？",
        "SELECT ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN view_to_cart_pct END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN view_to_cart_pct END), 2) AS v2c_diff_pp, ROUND((MAX(CASE WHEN month=DATE '2019-11-01' THEN carted END) / 30.0) / (MAX(CASE WHEN month=DATE '2019-10-01' THEN carted END) / 31.0), 2) AS daily_cart_multiple FROM monthly_funnel",
        ["monthly_funnel"])
    add("L4_diagnosis_attribution", "客单拆解", "对比 11 月 17 日大促高峰与 11 月平稳期（11/04–11/10）的平均单笔购买金额（amount_per_purchase_event）。",
        "SELECT CASE WHEN day = DATE '2019-11-17' THEN 'promo_peak' ELSE 'normal_week' END AS period, ROUND(SUM(recorded_amount) / SUM(purchase_events), 2) AS avg_order_val FROM kpi_daily WHERE day = DATE '2019-11-17' OR day BETWEEN DATE '2019-11-04' AND DATE '2019-11-10' GROUP BY period ORDER BY period",
        ["kpi_daily"])
    add("L4_diagnosis_attribution", "零购买占比", "11 月两段零购买异常窗口内累计产生的加购事件占 11 月全月总加购事件（qa_month）的百分比是多少？",
        "SELECT ROUND(100.0 * (SELECT SUM(cart_events) FROM hourly_events WHERE hour_utc >= TIMESTAMP '2019-11-01 00:00:00' AND cart_events > 0 AND purchase_events = 0) / (SELECT cart_events FROM qa_month WHERE month = DATE '2019-11-01'), 2) AS anomaly_cart_pct",
        ["hourly_events", "qa_month"])
    add("L4_diagnosis_attribution", "转化稳定性", "计算 10 月日加购到购买转化率的均值、标准差、最小值和最大值。",
        "SELECT ROUND(AVG(cart_to_buy_pct), 2) AS avg_pct, ROUND(STDDEV_SAMP(cart_to_buy_pct), 2) AS sd_pct, MIN(cart_to_buy_pct) AS min_pct, MAX(cart_to_buy_pct) AS max_pct FROM daily_cart_funnel WHERE month = DATE '2019-10-01'",
        ["daily_cart_funnel"])
    add("L4_diagnosis_attribution", "转化稳定性", "计算 11 月剔除 11/14–17 后剩余 26 天的日加购转化率均值和标准差。",
        "SELECT ROUND(AVG(cart_to_buy_pct), 2) AS avg_pct, ROUND(STDDEV_SAMP(cart_to_buy_pct), 2) AS sd_pct FROM daily_cart_funnel WHERE month = DATE '2019-11-01' AND cart_day NOT BETWEEN DATE '2019-11-14' AND DATE '2019-11-17'",
        ["daily_cart_funnel"])
    add("L4_diagnosis_attribution", "高潜品牌筛选", "在 11 月浏览量超过 100 万的品牌中，找出加购到购买比率（SUM(purchases)/NULLIF(SUM(carts),0)）最低的前 5 个品牌（潜在流失重点）。",
        "SELECT brand, SUM(views) AS views, SUM(carts) AS carts, SUM(purchases) AS purchases, ROUND(100.0 * SUM(purchases) / NULLIF(SUM(carts), 0), 2) AS buy_per_cart_pct FROM product_kpi WHERE month = DATE '2019-11-01' AND brand <> 'unknown' GROUP BY brand HAVING SUM(views) > 1000000 AND SUM(carts) > 0 ORDER BY buy_per_cart_pct ASC LIMIT 5",
        ["product_kpi"])
    add("L4_diagnosis_attribution", "双月留存对比", "对比 10 月和 11 月可观测队列的 D1 加权留存率差异（百分点）。",
        "WITH m AS (SELECT DATE_TRUNC('month', cohort_date)::DATE AS mon, 100.0 * SUM(retained_users) / SUM(cohort_users) AS ret FROM retention WHERE day_n = 1 AND observable = TRUE GROUP BY mon) SELECT ROUND(MAX(CASE WHEN mon=DATE '2019-10-01' THEN ret END), 2) AS oct_d1_pct, ROUND(MAX(CASE WHEN mon=DATE '2019-11-01' THEN ret END), 2) AS nov_d1_pct, ROUND(MAX(CASE WHEN mon=DATE '2019-11-01' THEN ret END) - MAX(CASE WHEN mon=DATE '2019-10-01' THEN ret END), 2) AS diff_pp FROM m",
        ["retention"])
    add("L4_diagnosis_attribution", "价格带低客单", "对比 10 月与 11 月 100 美元以下（0-<50 和 50-<100 合计）的购买笔数占当月总笔数的比例变化。",
        "WITH m AS (SELECT month, 100.0 * SUM(CASE WHEN price_band IN ('0-<50','50-<100') THEN purchases ELSE 0 END) / SUM(purchases) AS low_share FROM product_kpi GROUP BY month) SELECT ROUND(MAX(CASE WHEN month=DATE '2019-10-01' THEN low_share END), 2) AS oct_pct, ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN low_share END), 2) AS nov_pct, ROUND(MAX(CASE WHEN month=DATE '2019-11-01' THEN low_share END) - MAX(CASE WHEN month=DATE '2019-10-01' THEN low_share END), 2) AS diff_pp FROM m",
        ["product_kpi"])
    add("L4_diagnosis_attribution", "单客金额下跌归因", "结合 kpi_monthly，计算 11 月每买家金额下降中，单笔金额（amount_per_purchase_event）变化与人均频次变化的方向。",
        "SELECT month, ROUND(amount_per_buyer, 2) AS amt_per_buyer, ROUND(amount_per_purchase_event, 2) AS amt_per_order, ROUND(1.0 * purchase_events / buyers, 3) AS orders_per_buyer FROM kpi_monthly ORDER BY month",
        ["kpi_monthly"])
    add("L4_diagnosis_attribution", "全链路汇总", "生成双月核心经营与漏斗对账摘要：月份、月活、记录金额、浏览到加购率、加购到购买率、总事件行数。",
        "SELECT k.month, k.active_users, ROUND(k.recorded_amount, 2) AS recorded_amount, f.view_to_cart_pct, f.cart_to_buy_pct, q.event_rows FROM kpi_monthly k JOIN monthly_funnel f ON k.month = f.month JOIN qa_month q ON k.month = q.month ORDER BY k.month",
        ["kpi_monthly", "monthly_funnel", "qa_month"])

    assert len(items) == 120, f"Expected 120 questions, got {len(items)}"
    return items


def validate_and_save() -> None:
    items = build_questions()
    failures = []
    for it in items:
        res = execute_sql(it["gold_sql"], db_path=DEFAULT_DB)
        if not res.ok:
            failures.append((it["id"], f"SQL error: {res.error}"))
        elif res.row_count == 0:
            failures.append((it["id"], "Gold SQL returned 0 rows"))
        else:
            it["gold_row_count"] = res.row_count
            it["gold_preview"] = [list(map(str, r)) for r in res.rows[:3]]

    if failures:
        for qid, msg in failures:
            print(f"FAIL {qid}: {msg}")
        raise SystemExit(f"Benchmark validation failed: {len(failures)} / {len(items)}")

    OUT_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tier_counts = {}
    for it in items:
        tier_counts[it["tier"]] = tier_counts.get(it["tier"], 0) + 1
    print(f"PASS: Validated all {len(items)} gold SQLs -> {OUT_PATH}")
    for t, c in sorted(tier_counts.items()):
        print(f"  - {t}: {c} questions")


if __name__ == "__main__":
    validate_and_save()
