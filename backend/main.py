"""MetricFlow Studio · FastAPI Backend serving DuckDB analytics, SQLite workbench CRUD, and ChatBI."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.chatbi_service import PRESET_QUERIES, has_env_api_key, run_chatbi_query
from backend.jdsearch_case import JDSEARCH_PRESETS
from backend.db import ROOT_DIR, get_sqlite, init_sqlite, query_duckdb
from backend.stats_engine import calc_ab_sample_size, calc_ab_significance

app = FastAPI(title="MetricFlow Studio API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

init_sqlite()


# -------------------- Pydantic Models --------------------
class TaskCreate(BaseModel):
    title: str
    category: str = "异动排查"
    workspace: str = "REES46 电商双月案例"
    priority: str = "P1"
    status: str = "todo"
    owner: str = "仝渠"
    linked_metric: str = ""
    start_date: str = ""
    end_date: str = ""
    progress: int = 0
    description: str = ""


class TaskUpdate(BaseModel):
    title: str | None = None
    category: str | None = None
    priority: str | None = None
    status: str | None = None
    owner: str | None = None
    linked_metric: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    progress: int | None = None
    description: str | None = None


class DocCreate(BaseModel):
    title: str
    category: str = "诊断复盘"
    status: str = "draft"
    owner: str = "仝渠"
    workspace: str = "REES46 电商双月案例"
    content_md: str = ""


class DocUpdate(BaseModel):
    title: str | None = None
    category: str | None = None
    status: str | None = None
    content_md: str | None = None


class SampleSizeReq(BaseModel):
    baseline_rate: float = 0.05
    mde: float = 0.01
    alpha: float = 0.05
    power: float = 0.80
    daily_traffic: int = 2000


class SignificanceReq(BaseModel):
    ctrl_n: int = 8158
    ctrl_conv: int = 408
    treat_n: int = 8164
    treat_conv: int = 498
    alpha: float = 0.05


class ChatBIReq(BaseModel):
    question: str
    version: str = "V2"
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None


# -------------------- Helpers --------------------
def _detect_zero_windows(hourly_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    windows = []
    cur: list[dict[str, Any]] = []
    for row in hourly_rows:
        if (row["cart_events"] or 0) > 0 and (row["purchase_events"] or 0) == 0:
            cur.append(row)
        else:
            if len(cur) >= 3:
                windows.append(
                    {
                        "start": cur[0]["hour_utc"],
                        "end": cur[-1]["hour_utc"],
                        "hours": len(cur),
                        "cart_events": sum(r["cart_events"] or 0 for r in cur),
                    }
                )
            cur = []
    if len(cur) >= 3:
        windows.append(
            {
                "start": cur[0]["hour_utc"],
                "end": cur[-1]["hour_utc"],
                "hours": len(cur),
                "cart_events": sum(r["cart_events"] or 0 for r in cur),
            }
        )
    windows.sort(key=lambda w: w["hours"], reverse=True)
    return windows


# -------------------- 1. Workbench Summary --------------------
@app.get("/api/workbench/summary")
def get_workbench_summary() -> dict[str, Any]:
    kpi_m = query_duckdb("SELECT * FROM kpi_monthly ORDER BY month")
    sens = query_duckdb("SELECT * FROM sensitivity")
    model = query_duckdb("SELECT * FROM model_metrics WHERE split = 'test' LIMIT 1")
    hourly = query_duckdb("SELECT hour_utc, cart_events, purchase_events FROM hourly_events ORDER BY hour_utc")
    windows = _detect_zero_windows(hourly)

    conn = get_sqlite()
    tasks = [dict(r) for r in conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()]
    alerts = [dict(r) for r in conn.execute("SELECT * FROM alerts ORDER BY id DESC").fetchall()]
    todos = [dict(r) for r in conn.execute("SELECT * FROM todos ORDER BY id ASC").fetchall()]
    docs_count = conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    conn.close()

    nov = kpi_m[-1] if kpi_m else {}
    oct_m = kpi_m[0] if len(kpi_m) > 1 else {}
    rev_growth = (
        ((nov["recorded_amount"] - oct_m["recorded_amount"]) / oct_m["recorded_amount"] * 100.0)
        if oct_m and oct_m.get("recorded_amount")
        else 19.67
    )
    sens_map = {r["scope"]: r for r in sens}
    clean_conv = sens_map.get("nov_exclude_14_17", {}).get("cart_to_buy_pct", 47.59)
    raw_conv = sens_map.get("nov_full", {}).get("cart_to_buy_pct", 37.11)
    top_lift = model[0]["top_10pct_lift"] if model else 4.37

    priority_dist = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    status_dist = {"todo": 0, "diagnosing": 0, "experiment": 0, "done": 0}
    for t in tasks:
        priority_dist[t["priority"]] = priority_dist.get(t["priority"], 0) + 1
        status_dist[t["status"]] = status_dist.get(t["status"], 0) + 1

    module_progress = [
        {"name": "1.1 亿日志数仓与口径对账", "pct": 100, "status": "已完成"},
        {"name": "小时级异常窗口自动检测", "pct": 95, "status": "运行中"},
        {"name": "RFM + LightGBM/SHAP 归因", "pct": 90, "status": "已验证"},
        {"name": "购物车提醒 1:1 A/B 实验", "pct": 65, "status": "实验中"},
        {"name": "短视频搜推影视品类试点", "pct": 80, "status": "实验中"},
        {"name": "ChatBI 语义层 V2 (82.5%)", "pct": 83, "status": "迭代中"},
    ]

    return {
        "kpis": {
            "nov_amount": round(nov.get("recorded_amount", 275194990.5) / 1e8, 2),
            "rev_growth_pct": round(rev_growth, 2),
            "clean_conv_pct": round(clean_conv, 2),
            "raw_conv_pct": round(raw_conv, 2),
            "anomaly_windows": len(windows),
            "active_tasks": sum(1 for t in tasks if t["status"] != "done"),
            "total_tasks": len(tasks),
            "experiments_running": status_dist["experiment"],
            "top_lift": round(top_lift, 2),
            "docs_count": docs_count,
            "open_alerts": sum(1 for a in alerts if a["status"] == "open"),
        },
        "priority_dist": priority_dist,
        "status_dist": status_dist,
        "module_progress": module_progress,
        "tasks": tasks,
        "alerts": alerts,
        "todos": todos,
        "windows": windows,
    }


# -------------------- 2. Conversion Diagnostics --------------------
@app.get("/api/diagnostics")
def get_diagnostics(
    start: str = Query("2019-11-01"),
    end: str = Query("2019-11-30"),
    exclude_anomaly: bool = Query(True),
) -> dict[str, Any]:
    daily = query_duckdb(
        "SELECT cart_day, carted, purchased, cart_to_buy_pct FROM daily_cart_funnel WHERE cart_day BETWEEN CAST(? AS DATE) AND CAST(? AS DATE) ORDER BY cart_day",
        [start, end],
    )
    # Comparison period: Oct full
    oct_rows = query_duckdb(
        "SELECT SUM(carted) AS c, SUM(purchased) AS p FROM daily_cart_funnel WHERE cart_day BETWEEN DATE '2019-10-01' AND DATE '2019-10-31'"
    )
    oct_rate = (oct_rows[0]["p"] / oct_rows[0]["c"] * 100.0) if oct_rows and oct_rows[0]["c"] else 50.67

    anomaly_days = {"2019-11-14", "2019-11-15", "2019-11-16", "2019-11-17"}
    raw_carted = sum(r["carted"] for r in daily)
    raw_purchased = sum(r["purchased"] for r in daily)
    raw_rate = (raw_purchased / raw_carted * 100.0) if raw_carted else 0.0

    filtered = [r for r in daily if not (exclude_anomaly and r["cart_day"] in anomaly_days)]
    eff_carted = sum(r["carted"] for r in filtered)
    eff_purchased = sum(r["purchased"] for r in filtered)
    eff_rate = (eff_purchased / eff_carted * 100.0) if eff_carted else 0.0

    bridge = query_duckdb("SELECT * FROM amount_bridge LIMIT 1")
    hourly_focus = query_duckdb(
        "SELECT hour_utc, cart_events, purchase_events FROM hourly_events WHERE hour_utc BETWEEN TIMESTAMP '2019-11-12 00:00:00' AND TIMESTAMP '2019-11-18 23:00:00' ORDER BY hour_utc"
    )
    all_hourly = query_duckdb("SELECT hour_utc, cart_events, purchase_events FROM hourly_events ORDER BY hour_utc")
    windows = _detect_zero_windows(all_hourly)
    kpi_m = query_duckdb("SELECT * FROM kpi_monthly ORDER BY month")

    return {
        "range": {"start": start, "end": end, "exclude_anomaly": exclude_anomaly},
        "summary": {
            "eff_carted": eff_carted,
            "excluded_carted": raw_carted - eff_carted,
            "eff_purchased": eff_purchased,
            "eff_rate_pct": round(eff_rate, 2),
            "raw_rate_pct": round(raw_rate, 2),
            "oct_rate_pct": round(oct_rate, 2),
            "delta_pp": round(eff_rate - oct_rate, 2),
            "nov_amount": kpi_m[-1]["recorded_amount"] if kpi_m else 275194990.5,
        },
        "bridge": bridge[0] if bridge else {},
        "daily": daily,
        "hourly_focus": hourly_focus,
        "windows": windows,
    }


@app.post("/api/diagnostics/upload-csv")
async def upload_diagnostic_csv(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for r in reader:
        day = (r.get("cart_day") or r.get("day") or r.get("date") or "").strip()
        if not day:
            continue
        carted = int(float(r.get("carted", 0) or 0))
        purchased = int(float(r.get("purchased", 0) or 0))
        pct = round(purchased / carted * 100.0, 2) if carted > 0 else 0.0
        rows.append({"cart_day": day, "carted": carted, "purchased": purchased, "cart_to_buy_pct": pct})
    if not rows:
        raise HTTPException(status_code=400, detail="CSV 中未解析到有效行，请确保包含 cart_day,carted,purchased 列。")
    total_c = sum(r["carted"] for r in rows)
    total_p = sum(r["purchased"] for r in rows)
    low_days = [r for r in rows if r["carted"] > 0 and r["cart_to_buy_pct"] < 10.0]
    clean_rows = [r for r in rows if r not in low_days]
    clean_c = sum(r["carted"] for r in clean_rows)
    clean_p = sum(r["purchased"] for r in clean_rows)
    return {
        "filename": file.filename,
        "row_count": len(rows),
        "raw_rate_pct": round(total_p / total_c * 100.0, 2) if total_c else 0.0,
        "clean_rate_pct": round(clean_p / clean_c * 100.0, 2) if clean_c else 0.0,
        "detected_anomaly_days": [r["cart_day"] for r in low_days],
        "daily": rows,
    }


# -------------------- 3. Retention & Product Structure --------------------
@app.get("/api/structure")
def get_structure(search: str = Query(""), month: str = Query("2019-11-01")) -> dict[str, Any]:
    ret_summary = query_duckdb(
        """
        SELECT day_n,
               SUM(cohort_users) AS cohort_users,
               SUM(retained_users) AS retained_users,
               ROUND(100.0 * SUM(retained_users) / NULLIF(SUM(cohort_users), 0), 2) AS rate_pct
        FROM retention
        WHERE observable = TRUE
        GROUP BY day_n
        ORDER BY day_n
        """
    )
    ret_series = query_duckdb(
        """
        SELECT cohort_date, day_n, ROUND(retention_rate * 100.0, 2) AS rate_pct
        FROM retention
        WHERE observable = TRUE AND day_n IN (1, 7)
        ORDER BY cohort_date, day_n
        """
    )
    like_pat = f"%{search.strip().lower()}%"
    top_categories = query_duckdb(
        """
        SELECT COALESCE(NULLIF(category, ''), 'unknown') AS category,
               SUM(views) AS views, SUM(carts) AS carts, SUM(purchases) AS purchases,
               ROUND(SUM(recorded_amount), 2) AS amount,
               ROUND(100.0 * SUM(purchases) / NULLIF(SUM(carts), 0), 2) AS cart_to_buy_pct
        FROM product_kpi
        WHERE month = CAST(? AS DATE) AND LOWER(COALESCE(category, '')) LIKE ?
        GROUP BY 1
        ORDER BY amount DESC
        LIMIT 12
        """,
        [month, like_pat],
    )
    top_brands = query_duckdb(
        """
        SELECT COALESCE(NULLIF(brand, ''), 'unknown') AS brand,
               SUM(carts) AS carts, SUM(purchases) AS purchases,
               ROUND(SUM(recorded_amount), 2) AS amount,
               ROUND(100.0 * SUM(purchases) / NULLIF(SUM(carts), 0), 2) AS cart_to_buy_pct
        FROM product_kpi
        WHERE month = CAST(? AS DATE) AND brand IS NOT NULL AND brand != 'unknown'
          AND LOWER(brand) LIKE ?
        GROUP BY 1
        ORDER BY amount DESC
        LIMIT 12
        """,
        [month, like_pat],
    )
    return {
        "retention_summary": ret_summary,
        "retention_series": ret_series,
        "top_categories": top_categories,
        "top_brands": top_brands,
    }


# -------------------- 4. Growth: Segments, SHAP, A/B Lab --------------------
@app.get("/api/growth")
def get_growth() -> dict[str, Any]:
    segments = query_duckdb("SELECT * FROM segments_summary ORDER BY users DESC")
    shap = query_duckdb("SELECT * FROM lightgbm_shap ORDER BY mean_abs_shap DESC LIMIT 12")
    metrics = query_duckdb("SELECT * FROM model_metrics")
    return {"segments": segments, "shap": shap, "model_metrics": metrics}


@app.post("/api/ab/sample-size")
def ab_sample_size(req: SampleSizeReq) -> dict[str, Any]:
    try:
        return calc_ab_sample_size(req.baseline_rate, req.mde, req.alpha, req.power, req.daily_traffic)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/ab/significance")
def ab_significance(req: SignificanceReq) -> dict[str, Any]:
    try:
        return calc_ab_significance(req.ctrl_n, req.ctrl_conv, req.treat_n, req.treat_conv, req.alpha)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# -------------------- 5. Tasks, Alerts & Todos CRUD --------------------
@app.get("/api/tasks")
def list_tasks() -> list[dict[str, Any]]:
    conn = get_sqlite()
    rows = [dict(r) for r in conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()]
    conn.close()
    return rows


@app.post("/api/tasks")
def create_task(body: TaskCreate) -> dict[str, Any]:
    conn = get_sqlite()
    cur = conn.cursor()
    next_num = cur.execute("SELECT COUNT(*) + 1 FROM tasks").fetchone()[0]
    prefix = "EXP" if "实验" in body.category else ("STR" if "策略" in body.category else "ANL")
    code = f"{prefix}-2026-{next_num:02d}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    cur.execute(
        """
        INSERT INTO tasks (code, title, category, workspace, priority, status, owner, linked_metric, start_date, end_date, progress, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            code,
            body.title,
            body.category,
            body.workspace,
            body.priority,
            body.status,
            body.owner,
            body.linked_metric,
            body.start_date or datetime.now().strftime("%Y-%m-%d"),
            body.end_date or "2026-12-30",
            body.progress,
            body.description,
            now,
        ),
    )
    tid = cur.lastrowid
    conn.commit()
    row = dict(conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone())
    conn.close()
    return row


@app.patch("/api/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate) -> dict[str, Any]:
    conn = get_sqlite()
    existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="任务不存在")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE tasks SET {set_clause} WHERE id = ?", [*updates.values(), task_id])
        conn.commit()
    row = dict(conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone())
    conn.close()
    return row


@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: int) -> dict[str, Any]:
    conn = get_sqlite()
    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()
    conn.close()
    return {"deleted": task_id}


@app.post("/api/alerts/{alert_id}/convert")
def convert_alert_to_task(alert_id: int) -> dict[str, Any]:
    conn = get_sqlite()
    alert = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
    if not alert:
        conn.close()
        raise HTTPException(status_code=404, detail="告警不存在")
    next_num = conn.execute("SELECT COUNT(*) + 1 FROM tasks").fetchone()[0]
    code = f"ANL-2026-{next_num:02d}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    prio = "P0" if alert["severity"] == "high" else ("P1" if alert["severity"] == "medium" else "P2")
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks (code, title, category, workspace, priority, status, owner, linked_metric, start_date, end_date, progress, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            code,
            alert["title"],
            "异动排查",
            "REES46 电商双月案例",
            prio,
            "diagnosing",
            "仝渠",
            alert["source"],
            datetime.now().strftime("%Y-%m-%d"),
            "2026-12-28",
            15,
            alert["summary"],
            now,
        ),
    )
    tid = cur.lastrowid
    conn.execute("UPDATE alerts SET status = 'converted', linked_task_id = ? WHERE id = ?", (tid, alert_id))
    conn.commit()
    task = dict(conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone())
    conn.close()
    return {"task": task, "alert_id": alert_id}


@app.post("/api/todos/{todo_id}/toggle")
def toggle_todo(todo_id: int) -> dict[str, Any]:
    conn = get_sqlite()
    row = conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="待办不存在")
    new_done = 0 if row["done"] else 1
    conn.execute("UPDATE todos SET done = ? WHERE id = ?", (new_done, todo_id))
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone())
    conn.close()
    return updated


# -------------------- 6. Docs / PRD Center --------------------
@app.get("/api/docs")
def list_docs() -> list[dict[str, Any]]:
    conn = get_sqlite()
    rows = [dict(r) for r in conn.execute("SELECT * FROM docs ORDER BY id DESC").fetchall()]
    conn.close()
    return rows


@app.post("/api/docs")
def create_doc(body: DocCreate) -> dict[str, Any]:
    conn = get_sqlite()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO docs (title, category, status, owner, workspace, content_md, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (body.title, body.category, body.status, body.owner, body.workspace, body.content_md, now),
    )
    did = cur.lastrowid
    conn.commit()
    row = dict(conn.execute("SELECT * FROM docs WHERE id = ?", (did,)).fetchone())
    conn.close()
    return row


@app.patch("/api/docs/{doc_id}")
def update_doc(doc_id: int, body: DocUpdate) -> dict[str, Any]:
    conn = get_sqlite()
    existing = conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="文档不存在")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updates["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    conn.execute(f"UPDATE docs SET {set_clause} WHERE id = ?", [*updates.values(), doc_id])
    conn.commit()
    row = dict(conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone())
    conn.close()
    return row


@app.post("/api/docs/generate-diagnostic")
def generate_live_diagnostic_doc() -> dict[str, Any]:
    """Generate a live Markdown diagnostic report directly from DuckDB numbers."""
    bridge = query_duckdb("SELECT * FROM amount_bridge LIMIT 1")[0]
    sens = {r["scope"]: r for r in query_duckdb("SELECT * FROM sensitivity")}
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    md = f"""# 自动生成 · 电商转化诊断快报（{now}）

## 1. 大盘金额增长拆解（顺序替换法）
- **10 月基期记录金额**：`${bridge['base_amount']/1e8:.2f} 亿`
- **11 月实际记录金额**：`${bridge['comparison_amount']/1e8:.2f} 亿`（净增 `+${bridge['actual_change']/1e4:.1f} 万`）
- **月活拉动贡献**：`+${bridge['traffic_effect']/1e4:.1f} 万`
- **购买率贡献**：`+${bridge['conversion_effect']/1e4:.1f} 万`
- **单客金额变动**：`${bridge['spend_effect']/1e4:.1f} 万`

## 2. 加购转化敏感性排除重算
| 口径 | 有效加购会话 | 有序购买会话 | 加购转化率 |
| :--- | ---: | ---: | ---: |
| 10 月全量 (`oct_full`) | {sens['oct_full']['carted']:,} | {sens['oct_full']['purchased']:,} | **{sens['oct_full']['cart_to_buy_pct']:.2f}%** |
| 11 月原始 (`nov_full`) | {sens['nov_full']['carted']:,} | {sens['nov_full']['purchased']:,} | **{sens['nov_full']['cart_to_buy_pct']:.2f}%** |
| 11 月剔除 11/14–17 (`nov_exclude_14_17`) | {sens['nov_exclude_14_17']['carted']:,} | {sens['nov_exclude_14_17']['purchased']:,} | **{sens['nov_exclude_14_17']['cart_to_buy_pct']:.2f}%** |

> 结论：排除两段零购买采集空窗后，11 月加购转化率回升至 **{sens['nov_exclude_14_17']['cart_to_buy_pct']:.2f}%**，锁定 **{sens['oct_full']['cart_to_buy_pct'] - sens['nov_exclude_14_17']['cart_to_buy_pct']:.2f}pp** 真实流失。
"""
    conn = get_sqlite()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO docs (title, category, status, owner, workspace, content_md, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (f"《实时 DuckDB 转化诊断快报 {datetime.now().strftime('%m-%d %H:%M')}》", "诊断复盘", "draft", "仝渠", "REES46 电商双月案例", md, now),
    )
    did = cur.lastrowid
    conn.commit()
    row = dict(conn.execute("SELECT * FROM docs WHERE id = ?", (did,)).fetchone())
    conn.close()
    return row


# -------------------- 7. Semantic Knowledge Base --------------------
@app.get("/api/knowledge")
def get_knowledge() -> dict[str, Any]:
    yaml_path = ROOT_DIR / "semantic" / "metrics.yaml"
    data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    items = []
    idx = 1
    for m in (data.get("metrics") or data.get("business_metrics") or []):
        items.append(
            {
                "id": f"kb-{idx}",
                "type": "业务口径",
                "title": m.get("name", ""),
                "summary": m.get("definition", ""),
                "tags": m.get("aliases", [])[:4],
                "detail": f"**标准定义**：{m.get('definition', '')}\n\n**推荐公式 / SQL**：\n```sql\n{m.get('formula', '')}\n```\n\n**避坑提醒**：{m.get('pitfall', '无')}",
                "updated_at": "2026-12-18",
            }
        )
        idx += 1

    for tname, tinfo in data.get("tables", {}).items():
        cols_md = "\n".join(f"- `{c}`: {desc}" for c, desc in tinfo.get("columns", {}).items())
        items.append(
            {
                "id": f"kb-{idx}",
                "type": "数仓表结构",
                "title": f"DuckDB 表：{tname}",
                "summary": tinfo.get("description", ""),
                "tags": tinfo.get("keywords", [])[:4],
                "detail": f"**表说明**：{tinfo.get('description', '')}\n\n**字段字典**：\n{cols_md}",
                "updated_at": "2026-12-18",
            }
        )
        idx += 1

    sops = [
        {
            "id": f"kb-{idx}",
            "type": "分析 SOP",
            "title": "大促期指标异动三步排查法",
            "summary": "先对账采集与口径，再按时间/渠道下钻定位空窗，最后做敏感性排除重算与真实流失归因。",
            "tags": ["异常诊断", "口径对账", "敏感性重算"],
            "detail": "1. **口径校验**：核对订单表与点击流埋点一致性。\n2. **小时级下钻**：扫描连续零转化窗口，排除系统性采集故障。\n3. **分层归因**：按品类、价格带、RFM 人群定位真实流失环节。",
            "updated_at": "2026-12-18",
        },
        {
            "id": f"kb-{idx+1}",
            "type": "分析 SOP",
            "title": "A/B 策略实验上线与 SRM 校验规范",
            "summary": "实验前测算最小样本量与周期，上线 24h 内必须做卡方 SRM 校验，并锁定主指标与负反馈护栏。",
            "tags": ["A/B 实验", "SRM", "护栏指标"],
            "detail": "1. **样本量**：双侧 α=0.05，功效 80%，按 MDE 测算每组最小样本量。\n2. **SRM 校验**：卡方检验 `p < 0.01` 视为分流异常，立即停止结论判定。\n3. **护栏指标**：退订率、负反馈率、人均时长无显著恶化方可全量。",
            "updated_at": "2026-12-18",
        },
    ]
    items.extend(sops)
    return {"items": items, "counts": {
        "all": len(items),
        "业务口径": sum(1 for i in items if i["type"] == "业务口径"),
        "数仓表结构": sum(1 for i in items if i["type"] == "数仓表结构"),
        "分析 SOP": sum(1 for i in items if i["type"] == "分析 SOP"),
    }}


# -------------------- 8. ChatBI (Text-to-SQL) --------------------
@app.get("/api/chatbi/status")
def chatbi_status() -> dict[str, Any]:
    return {
        "env_key_configured": has_env_api_key(),
        "presets": [{"question": p["question"], "tag": p["tag"]} for p in PRESET_QUERIES + JDSEARCH_PRESETS],
    }


@app.post("/api/chatbi/query")
def chatbi_query(req: ChatBIReq) -> dict[str, Any]:
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="问题不能为空")
    try:
        return run_chatbi_query(
            question=req.question,
            version=req.version,
            api_key=req.api_key,
            base_url=req.base_url,
            model=req.model,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -------------------- 9. AI Eval & Bad Case Benchmark (120 Questions) --------------------
EVAL_JSON_PATH = ROOT_DIR / "data" / "eval" / "detailed_results.json"


def _load_eval_data() -> dict[str, Any]:
    if not EVAL_JSON_PATH.exists():
        raise HTTPException(status_code=404, detail="未找到 120 题评测结果文件")
    return json.loads(EVAL_JSON_PATH.read_text(encoding="utf-8"))


@app.get("/api/eval/summary")
def get_eval_summary() -> dict[str, Any]:
    data = _load_eval_data()
    return {
        "generated_at": data.get("generated_at"),
        "model": data.get("model"),
        "summary": data.get("summary", {}),
    }


@app.get("/api/eval/cases")
def get_eval_cases(
    tier: str = Query("all"),
    status: str = Query("all"),
    search: str = Query(""),
) -> dict[str, Any]:
    data = _load_eval_data()
    recs = data.get("records", {})
    v0_map = {r["id"]: r for r in recs.get("V0", [])}
    v1_map = {r["id"]: r for r in recs.get("V1", [])}
    v2_list = recs.get("V2", [])

    kw = search.strip().lower()
    merged = []
    for r2 in v2_list:
        qid = r2["id"]
        r0 = v0_map.get(qid, {})
        r1 = v1_map.get(qid, {})
        if tier != "all" and r2.get("tier") != tier:
            continue
        if status == "v2_fixed" and not (not r0.get("exact_match") and r2.get("exact_match")):
            continue
        if status == "v2_wrong" and r2.get("exact_match"):
            continue
        if status == "v2_pass" and not r2.get("exact_match"):
            continue
        if kw and kw not in r2.get("question", "").lower() and kw not in qid.lower() and kw not in (r2.get("topic") or "").lower():
            continue
        merged.append(
            {
                "id": qid,
                "tier": r2.get("tier"),
                "topic": r2.get("topic"),
                "question": r2.get("question"),
                "gold_sql": r2.get("gold_sql"),
                "v0_pass": bool(r0.get("exact_match")),
                "v1_pass": bool(r1.get("exact_match")),
                "v2_pass": bool(r2.get("exact_match")),
                "v0_bad_case": r0.get("bad_case"),
                "v2_bad_case": r2.get("bad_case"),
                "v0_sql": r0.get("pred_sql", ""),
                "v2_sql": r2.get("pred_sql", ""),
                "v2_latency_ms": r2.get("latency_ms", 0),
            }
        )
    return {"total": len(merged), "cases": merged}


# -------------------- Static Frontend --------------------
FRONTEND_DIR = ROOT_DIR / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))
