"""Database layer: DuckDB (read-only analytics warehouse) + SQLite (workbench CRUD)."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb

ROOT_DIR = Path(__file__).resolve().parent.parent
DUCKDB_PATH = ROOT_DIR / "data" / "warehouse.duckdb"
SQLITE_PATH = ROOT_DIR / "data" / "studio.db"


def query_duckdb(sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        cur = con.execute(sql, params or [])
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        result = []
        for r in rows:
            item = {}
            for k, v in zip(cols, r):
                if hasattr(v, "isoformat"):
                    item[k] = v.isoformat()
                else:
                    item[k] = v
            result.append(item)
        return result
    finally:
        con.close()


def get_sqlite() -> sqlite3.Connection:
    conn = sqlite3.connect(str(SQLITE_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_sqlite() -> None:
    conn = get_sqlite()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '异动排查',
            workspace TEXT NOT NULL DEFAULT 'REES46 电商双月案例',
            priority TEXT NOT NULL DEFAULT 'P1',
            status TEXT NOT NULL DEFAULT 'todo',
            owner TEXT NOT NULL DEFAULT '仝渠',
            linked_metric TEXT DEFAULT '',
            start_date TEXT DEFAULT '',
            end_date TEXT DEFAULT '',
            progress INTEGER DEFAULT 0,
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS docs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '诊断复盘',
            status TEXT NOT NULL DEFAULT 'approved',
            owner TEXT NOT NULL DEFAULT '仝渠',
            workspace TEXT NOT NULL DEFAULT 'REES46 电商双月案例',
            content_md TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'high',
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            linked_task_id INTEGER,
            created_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            tag TEXT NOT NULL DEFAULT '诊断',
            due_time TEXT NOT NULL DEFAULT '今日 18:00',
            done INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    # Seed realistic data if empty
    if cur.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        seed_tasks = [
            (
                "ANL-2026-01",
                "核对 11/14–11/17 两段零购买采集空窗（37h & 11h）",
                "异动排查",
                "REES46 电商双月案例",
                "P0",
                "diagnosing",
                "仝渠",
                "同会话有序加购转化率 (cart_to_buy_pct)",
                "2026-12-10",
                "2026-12-19",
                75,
                "11 月 14 日 19:00 至 16 日 08:00 连续 37 小时、17 日 02:00 至 12:00 连续 11 小时出现有加购无购买记录。需与数仓/埋点同学对账订单底表，确认是采集上报中断还是支付链路故障。",
                now,
            ),
            (
                "ANL-2026-02",
                "定位剔除采集空窗后剩余 3.08pp 真实加购流失",
                "归因分析",
                "REES46 电商双月案例",
                "P0",
                "diagnosing",
                "仝渠",
                "排除故障后加购转化率 (47.59% vs 50.67%)",
                "2026-12-12",
                "2026-12-21",
                55,
                "排除 11/14–17 后转化率由 37.11% 回升至 47.59%，但仍较 10 月基期低 3.08pp。需按电子数码/家电主力品类与高客单价带下钻拆解真实流失来源。",
                now,
            ),
            (
                "EXP-2026-03",
                "高分人群购物车提醒 1:1 召回实验上线",
                "A/B 实验",
                "REES46 电商双月案例",
                "P1",
                "experiment",
                "仝渠",
                "7日召回购买率 (MDE +1.0pp, α=0.05, 功效80%)",
                "2026-12-14",
                "2026-12-28",
                65,
                "基于 LightGBM 购买意愿 Top 10% 人群（购买率为均值 4.37 倍）设计用户级 1:1 随机分组，每组样本量 8,158 人；设置退订率与消息关闭率作为负反馈护栏。",
                now,
            ),
            (
                "EXP-2026-04",
                "短视频搜推联动：影视和短剧高潜品类 1:1 试点",
                "A/B 实验",
                "短视频搜推联动策略",
                "P1",
                "experiment",
                "仝渠",
                "主动搜索率 (6.02‰) & 有效点击率",
                "2026-12-13",
                "2026-12-26",
                80,
                "验证期影视和短剧、音乐、二次元以 18% 曝光贡献 27% 主动搜索（1.66倍）。选定体量最大的影视和短剧品类设计 1:1 试点，主指标锁定有效点击，护栏为观看时长与负反馈。",
                now,
            ),
            (
                "ANL-2026-05",
                "诊断推荐流相关词入口点击率偏低（60.8%）问题",
                "异动排查",
                "短视频搜推联动策略",
                "P1",
                "todo",
                "仝渠",
                "搜索入口点击率 & 5分钟再搜率 (39.7%)",
                "2026-12-18",
                "2026-12-25",
                20,
                "聚合 26.8 万个搜索会话发现，推荐流相关词入口点击率仅 60.8%，且 5 分钟再搜率高达 39.7%，说明引流词与内容相关性不足，需优化触发词质量而非盲目扩量。",
                now,
            ),
            (
                "STR-2026-06",
                "RFM 三类运营人群差异化触达方案评审",
                "策略落地",
                "REES46 电商双月案例",
                "P2",
                "done",
                "仝渠",
                "高价值/潜力/沉睡人群复购率",
                "2026-12-05",
                "2026-12-15",
                100,
                "覆盖 697,470 名历史买家，完成 RFM 规则分层与 4 簇 K-means 交叉验证，输出高价值 VIP 权益、潜力人群满减券、沉睡人群召回三套差异化触达 SOP。",
                now,
            ),
            (
                "AI-2026-07",
                "ChatBI 语义层口径对齐与 L4 多步归因优化",
                "数据基建",
                "REES46 电商双月案例",
                "P2",
                "todo",
                "仝渠",
                "Text-to-SQL EX 准确率 (当前 82.50%)",
                "2026-12-19",
                "2026-12-30",
                35,
                "120 题评测显示 V2 准确率较 V0 提升 +36.67pp 至 82.50%，剩余错题集中在 L4 多步异动归因的粒度对齐，计划引入 Plan-and-Execute 子查询规划。",
                now,
            ),
        ]
        cur.executemany(
            """
            INSERT INTO tasks (code, title, category, workspace, priority, status, owner, linked_metric, start_date, end_date, progress, description, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            seed_tasks,
        )

    if cur.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        seed_docs = [
            (
                "《11 月电商转化骤降诊断与促活策略复盘》",
                "诊断复盘",
                "approved",
                "仝渠",
                "REES46 电商双月案例",
                """# 11 月电商转化骤降诊断与促活策略复盘

## 1. 背景与核心结论
基于 REES46 2019 年 10–11 月 **1.10 亿条**点击流日志，11 月记录购买金额较 10 月上涨 **+19.67%**（`$2.30亿 → $2.75亿`），但同会话有序加购转化率由 **50.67%** 骤降至 **37.11%**。

- **金额增长驱动（顺序替换法）**：月活增加 67.38 万人贡献 **+$5,127 万**，购买率提升贡献 **+$1,135 万**，每买家金额回落拖累 **-$1,738 万**。
- **转化暴跌主因（小时级下钻）**：检出两段「有加购、零购买记录」采集空窗（11/14 19:00 起连续 **37 小时**，11/17 02:00 起连续 **11 小时**）。
- **敏感性排除重算**：按首次合格加购日剔除 11/14–17 后，转化率由 **37.11%** 回升至 **47.59%**，锁定 **3.08 个百分点** 真实流失。

## 2. 人群分层与特征归因
- 覆盖 **697,470** 位历史买家，结合 RFM 规则与 4 簇 K-means 划分为高价值、潜力、沉睡三类人群。
- LightGBM 购买倾向模型测试集 **ROC-AUC = 0.784**，Top 10% 高分人群购买率为总体均值的 **4.37 倍**；SHAP 归因显示历史购买频次、近期加购深度与客单价带是最强正向特征。

## 3. 下一步动作
1. 与数据研发对账 11/14–17 订单底表与埋点链路，修复采集监控告警。
2. 对 Top 10% 高潜加购未购人群启动 **购物车提醒 1:1 A/B 召回实验**（每组 8,158 人，退订率作护栏）。
""",
                now,
            ),
            (
                "《购物车提醒 1:1 召回实验方案 PRD》",
                "实验 PRD",
                "review",
                "仝渠",
                "REES46 电商双月案例",
                """# 购物车提醒 1:1 召回实验方案 PRD

## 1. 实验目标
针对加购后 24 小时未下单的潜力与高分倾向用户，通过 Push/站内信发送购物车库存/降价提醒，验证对 7 日购买转化率的净增量。

## 2. 分流与样本量测算
- **分流单位**：用户级（`user_id` 哈希），1:1 随机分组。
- **统计参数**：基线转化率 `5.0%`，最小可检测提升 `MDE = +1.0pp`（目标 `6.0%`），双侧显著性 `α = 0.05`，统计功效 `1 - β = 80%`。
- **计划样本量**：每组 **8,158 人**（总计 **16,316 人**），预计实验运行周期 14 天。

## 3. 指标体系与护栏
- **核心北极星指标**：加购后 7 日购买转化率、人均净增 GMV。
- **辅助观察指标**：消息点击率、次日回访率。
- **负反馈护栏**：消息退订率上升 ≤ 0.3pp、App 卸载率无显著恶化、SRM 分流检验 `p > 0.01`。
""",
                now,
            ),
            (
                "《短视频搜推联动：高潜品类筛选与搜索入口试点方案》",
                "策略方案",
                "approved",
                "仝渠",
                "短视频搜推联动策略",
                """# 短视频搜推联动：高潜品类筛选与搜索入口试点方案

## 1. 数据核验与品类筛选
- 核验快手 **1,066 万条**推荐与搜索日志，清洗分发时间戳错配及稀疏标签。
- 按前 5 天筛选、后 3 天验证切分样本，并用**用户聚类标准误**验证稳健性。
- 圈定 **影视和短剧、音乐、二次元** 为高潜品类：验证期以 **18%** 曝光贡献 **27%** 主动搜索，主动搜索率达 **6.02‰**，是其他品类的 **1.66 倍** 且统计显著。

## 2. 搜索入口质量诊断
- 聚合 **26.8 万个**搜索会话对比各入口表现，发现**推荐流相关词入口**点击率偏低至 **60.8%**，且 5 分钟再搜率高达 **39.7%**。
- 结论：搜推联动策略不能只考核搜索量（PV），必须兼顾点击质量与二次改写率。

## 3. 试点上线设计
- 优先选定体量最大的 **影视和短剧** 品类开展 1:1 试点实验。
- 主指标锁定**搜索有效点击率**，护栏监控**推荐流人均观看时长**与**负反馈率**。
""",
                now,
            ),
        ]
        cur.executemany(
            """
            INSERT INTO docs (title, category, status, owner, workspace, content_md, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            seed_docs,
        )

    if cur.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        seed_alerts = [
            (
                "自动异动巡检",
                "high",
                "检测到连续 37 小时零购买窗口（11/14 19:00 – 11/16 08:00 UTC）",
                "窗口内产生 676,971 次加购/浏览事件，但购买记录为 0，拉低 11 月整体加购转化率 10.48pp。",
                "converted",
                1,
                now,
            ),
            (
                "自动异动巡检",
                "high",
                "检测到第二段连续 11 小时零购买窗口（11/17 02:00 – 12:00 UTC）",
                "建议与 11/14 故障合并排查埋点上报队列积压或支付回调丢失问题。",
                "open",
                None,
                now,
            ),
            (
                "业务方提问",
                "medium",
                "大促期电子数码品类每买家金额由 $662 降至 $623，是否需要补贴高客单？",
                "需下钻高价带与中低价带的买家结构占比变化，判断是新客稀释还是老客降级。",
                "open",
                None,
                now,
            ),
            (
                "实验护栏监控",
                "low",
                "推荐流相关词搜索入口 5 分钟再搜率达 39.7%，超出 30% 警戒线",
                "相关词点击后满足度偏低，建议优化影视/短剧试点词表并过滤泛词。",
                "open",
                None,
                now,
            ),
        ]
        cur.executemany(
            """
            INSERT INTO alerts (source, severity, title, summary, status, linked_task_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            seed_alerts,
        )

    if cur.execute("SELECT COUNT(*) FROM todos").fetchone()[0] == 0:
        seed_todos = [
            ("复核 11/14–11/17 排除重算口径并同步业务方", "异常诊断", "今日 14:00", 1),
            ("核验购物车提醒 1:1 实验样本量（每组 8,158 人）", "A/B 实验", "今日 16:30", 0),
            ("使用 ChatBI 验证 11 月 Top 10 品牌转化率变化", "AI 取数", "今日 17:30", 0),
            ("评审《短视频搜推联动试点方案》护栏指标", "策略评审", "明日 10:00", 0),
        ]
        cur.executemany(
            "INSERT INTO todos (title, tag, due_time, done) VALUES (?, ?, ?, ?)",
            seed_todos,
        )

    conn.commit()
    conn.close()
