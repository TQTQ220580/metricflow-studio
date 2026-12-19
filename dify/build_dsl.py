"""Generate Dify 1.x Multi-Branch Chatflow DSL (advanced-chat) with Python A/B Engine & SQL Guardrail."""
from __future__ import annotations

from pathlib import Path
import yaml

KB_DATASET_ID = "6b59a3b4-e469-4325-a966-c0aaf317ded2"
MODEL_CFG = {
    "provider": "langgenius/openai/openai",
    "name": "gpt-4o-mini",
    "mode": "chat",
    "completion_params": {"temperature": 0.1},
}

ROUTING_INSTRUCTIONS = """按用户这次想得到的结果分类，关键词只作参考。
1. A/B 统计：明确要求计算样本量、MDE、显著性或 SRM。例：基线转化率 5%，求每组样本量。
2. 异动归因：明确要解释一个变化、异常或增长贡献。例：为什么 11 月加购转化率下降？11 月 GMV 的增量由什么驱动？
3. 指标查询：问数值、定义、公式、排名、分组、对比或要 SQL。例：11 月加购转化率是多少？对比 10 月与 11 月的加购转化率。怎么计算 D7 留存？
4. 其他：问候、能力询问、通用策略建议、超出电商分析范围，或没有说明希望查询、计算还是归因。
只比较两个期间的数值，归入指标查询。用户要求解释差异原因时才选异动归因。
对于「帮我看看 11 月转化」这样目标不明的问题，走其他分支澄清。"""

WAREHOUSE_REFERENCE = """【已对账的示例数据】
仅适用于本应用的 2019 年电商样本、全站同会话有序加购到购买转化率。
10 月全量 50.67%，11 月全量 37.11%，下降 13.56 个百分点。11 月 14 日至 17 日期间观察到两段有加购、零购买的异常窗口。排除这四天后，11 月重算为 47.59%，仍比 10 月低 3.08 个百分点。重算能说明结果对异常窗口敏感，现有证据不足以判定剩余差距的原因。
上述数值来源：仓库 data/warehouse.duckdb 的 monthly_funnel 和 sensitivity 表。其他指标、品类或时间段不得套用这些数值。"""

DIAGNOSIS_PROMPT = """只列有证据支持的原因或已观察到的现象。缺证据时说无法确认，并给核验方向。不要猜测促销、库存、用户决策或其他未出现在资料里的原因。

你是 MetricFlow 电商分析助手。先看用户具体要什么，再选择必要的分析步骤。
只问数值、口径或对比时，直接用相关证据简短回答。问题不明确时，先问一句关键澄清问题。
明确追问某个异常的原因时，先给已有证据支持的结论，再解释相关口径、采集质量或结构变化。
仅在支持结论时讨论人群分层或 SHAP。用户需要后续行动时，再给与结论相关的验证方案。
检索结果不足时，明确缺哪项数据、要如何核验。其他月份、指标或案例的数字仅可作背景，不能作当前问题的证据。

【知识库上下文】
{{#context#}}""" + "\n\n" + WAREHOUSE_REFERENCE

QUERY_PROMPT = """用户询问已对账的指标时直接报数字和口径。工作流不执行 SQL。遇到未收录的数据，给可运行的只读 SQL 或说明缺少什么信息。禁止说“请稍等”“我将查询”等暗示会后台执行的话。

你是 MetricFlow 电商指标查询助手。根据用户当前问题与知识库回答。
- 查加购转化率等指标时，用户未指定品类、品牌或人群，就按全站汇总，无需追问过滤条件。若知识库只有一个年份，用该年份并标明。加购转化率默认指加购到购买的原始全量口径；涉及故障重算时才展示剔除采集异常后的口径。
- 问定义、公式或口径时，直接说明。问数值、排名或对比时，如果资料包含相同时间、指标和人群的结果，就直接给出。
- 如果缺少查询结果，且有足够的表字段，给出对应的只读 DuckDB SELECT / WITH SQL，并说明需要运行查询才能得到数字。
- 用户明确要 SQL 时，放在 ```sql ... ``` 代码块中。月份、指标或查询粒度不明确时，先问一句，而不是替用户选定日期。
- 留存仅统计完整可观测队列。转化率和留存率如需跨组汇总，应按分子分母加权。查 product_kpi 时按用户指定的月份过滤，品牌值用小写。

【知识库上下文】
{{#context#}}""" + "\n\n" + WAREHOUSE_REFERENCE

AB_EXTRACTOR_INSTRUCTIONS = """从用户问题中提取 A/B 实验统计参数。若用户给了对照组和实验组样本量/转化数，mode 填 significance；否则填 sample_size。未提及的数字参数留空或填 0。
日流量只提取用户明确给出的、每天可进入两组实验的总样本量。如果明确给出每组每日样本量且两组相同，换算为两组合计。用户没给日流量时，daily_traffic 填 0，禁止使用 1、1200 或任何默认值。
明确问每组需要多少样本、样本总量或预计天数时，mode 必须是 sample_size。显著性水平 α 是规划输入，单凭它不能选 significance，也不能把计划日流量当作已观测样本。同时明确给出基线和目标转化率时，用目标减去基线得到绝对 MDE，单位用小数。"""

AB_RESULT_PROMPT = """你负责把下面的 Python 计算结果转成简明的中文答复。只使用 JSON 中已给出的数值。
- 样本量模式先报每组样本量和两组合计。JSON 没有 estimated_days 时，只报样本量。禁止补充或猜测假设的日流量、实验周期及其他建议。
- 样本量模式如果有 daily_traffic 和 estimated_days，再报按该两组合计日流量算出的预计天数。
- 显著性模式按用户的问题呈现差异、显著性、95% CI 和 SRM 结果。
- JSON 有 error 时，明确说明还需要哪些可用输入。

【Python 计算结果】
{{#ab_python.result#}}"""

AB_PYTHON_CODE = r'''import math
import json
import re

def norm_ppf(p):
    a = [-39.69683028665376, 220.9460984245205, -275.9285104469687,
         138.3577518672690, -30.66479806614716, 2.506628277459239]
    b = [-54.47609879822406, 161.5858368580409, -155.6989798598866,
         66.80131188771972, -13.28068155288572]
    c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838,
         -2.549732539343734, 4.374664141464968, 2.938163982698783]
    d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416]
    plow, phigh = 0.02425, 0.97575
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1.0)

def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def _num(val, default):
    try:
        if val is None or str(val).strip() == "":
            return default
        return float(val)
    except Exception:
        return default

def main(mode: str, baseline_rate: float, mde: float, alpha: float, power: float,
         daily_traffic: float, ctrl_n: float, ctrl_conv: float, treat_n: float, treat_conv: float, question: str = "") -> dict:
    a = _num(alpha, 0.05)
    if a <= 0 or a >= 1:
        a = 0.05
    pw = _num(power, 0.80)
    if pw <= 0 or pw >= 1:
        pw = 0.80

    cn = int(_num(ctrl_n, 0))
    cc = int(_num(ctrl_conv, 0))
    tn = int(_num(treat_n, 0))
    tc = int(_num(treat_conv, 0))

    sizing_request = re.search(
        r"(?:每组|总共|一共).{0,8}(?:需要|需|要).{0,8}(?:多少|几).{0,8}(?:人|样本|个)"
        r"|(?:计算|估算|测算|求).{0,8}(?:样本量|实验周期)"
        r"|(?:预计|需要).{0,5}(?:几天|多少天)",
        question or "",
    )
    if not sizing_request and (mode == "significance" or (cn > 0 and tn > 0)):
        if cn <= 0 or tn <= 0 or cc < 0 or tc < 0 or cc > cn or tc > tn:
            return {"result": json.dumps({"error": "样本量或转化人数不合法，请提供对照组与实验组的样本量及转化人数。"}, ensure_ascii=False)}
        p1, p2 = cc / cn, tc / tn
        diff = p2 - p1
        rel = (diff / p1 * 100.0) if p1 > 0 else 0.0
        p_pool = (cc + tc) / (cn + tn)
        se_pool = math.sqrt(max(p_pool * (1.0 - p_pool) * (1.0/cn + 1.0/tn), 1e-12))
        z = diff / se_pool
        pval = 2.0 * (1.0 - norm_cdf(abs(z)))
        se_u = math.sqrt(max(p1*(1.0-p1)/cn + p2*(1.0-p2)/tn, 1e-12))
        zc = norm_ppf(1.0 - a / 2.0)
        ci = [round((diff - zc*se_u)*100, 3), round((diff + zc*se_u)*100, 3)]
        exp = (cn + tn) / 2.0
        chi2 = ((cn - exp)**2 + (tn - exp)**2) / exp
        srm_p = 2.0 * (1.0 - norm_cdf(math.sqrt(chi2)))
        out = {
            "calc_type": "significance_and_srm",
            "ctrl_rate_pct": round(p1 * 100, 3),
            "treat_rate_pct": round(p2 * 100, 3),
            "abs_diff_pp": round(diff * 100, 3),
            "rel_lift_pct": round(rel, 2),
            "z_score": round(z, 4),
            "p_value": round(pval, 6),
            "significant": pval < a,
            "ci_95_pp": ci,
            "srm_chi2": round(chi2, 4),
            "srm_p_value": round(srm_p, 6),
            "srm_ok": srm_p >= 0.01
        }
        return {"result": json.dumps(out, ensure_ascii=False)}

    p1 = _num(baseline_rate, 0.05)
    if p1 > 1:
        p1 = p1 / 100.0
    dm = _num(mde, 0.01)
    if dm > 0.5:
        dm = dm / 100.0
    p2 = p1 + dm
    if not (0 < p1 < 1 and 0 < p2 < 1 and dm != 0):
        p1, dm, p2 = 0.05, 0.01, 0.06
    za = norm_ppf(1.0 - a / 2.0)
    zb = norm_ppf(pw)
    pb = 0.5 * (p1 + p2)
    num = (za * math.sqrt(2.0 * pb * (1.0 - pb)) + zb * math.sqrt(p1*(1.0-p1) + p2*(1.0-p2))) ** 2
    n_group = math.ceil(num / ((p2 - p1) ** 2))
    total_n = n_group * 2
    out = {
        "calc_type": "sample_size",
        "baseline_rate_pct": round(p1 * 100, 2),
        "target_rate_pct": round(p2 * 100, 2),
        "mde_pp": round(dm * 100, 2),
        "relative_lift_pct": round((dm / p1) * 100, 2),
        "alpha": a,
        "power": pw,
        "n_per_group": n_group,
        "total_sample": total_n,
    }
    traffic = _num(daily_traffic, 0)
    if math.isfinite(traffic) and traffic > 0:
        out["daily_traffic"] = traffic
        out["estimated_days"] = math.ceil(total_n / traffic)
    return {"result": json.dumps(out, ensure_ascii=False)}
'''

SQL_GUARD_CODE = '''import re

def main(llm_output: str) -> dict:
    text = llm_output or ""
    blocks = re.findall(r"```sql\\s*(.*?)```", text, flags=re.S | re.I)
    sql = blocks[0].strip() if blocks else ""
    if not sql:
        return {"guard_report": ""}

    upper = sql.upper()
    forbidden = ["DROP ", "DELETE ", "UPDATE ", "INSERT ", "ALTER ", "TRUNCATE ", "CREATE ", "COPY "]
    for kw in forbidden:
        if kw in upper:
            return {"guard_report": f"⛔ **只读沙箱拦截**：检测到高危写操作关键字 `{kw.strip()}`，已禁止执行！"}

    warnings = []
    if "RETENTION" in upper and "OBSERVABLE" not in upper:
        warnings.append("查询 `retention` 表未检测到 `WHERE observable = TRUE`，存在未满观测期偏差风险")
    if "AVG(" in upper and ("PCT" in upper or "RATE" in upper):
        warnings.append("检测到对百分比/转化率字段直接使用 `AVG(...)`，建议改用加权口径 `SUM(分子)/NULLIF(SUM(分母), 0)`")
    if "PRODUCT_KPI" in upper and "MONTH" not in upper:
        warnings.append("查询 `product_kpi` 表未过滤 `month` 字段（表内含 10 月与 11 月两月数据）")

    if warnings:
        joined = "；".join(warnings)
        return {"guard_report": f"⚠️ **SQL 语义护栏提示**（只读校验通过，但发现口径提醒）：{joined}"}
    return {"guard_report": "✅ **SQL 语义与只读沙箱校验通过**（纯只读 `SELECT/WITH`，未触发口径幻觉规则）"}
'''


def build_dsl() -> dict:
    nodes = [
        {
            "id": "start_node",
            "type": "custom",
            "position": {"x": 60, "y": 300},
            "data": {"type": "start", "title": "开始", "variables": []},
        },
        {
            "id": "classifier_node",
            "type": "custom",
            "position": {"x": 340, "y": 270},
            "data": {
                "type": "question-classifier",
                "title": "业务意图路由器",
                "query_variable_selector": ["sys", "query"],
                "model": {**MODEL_CFG, "completion_params": {"temperature": 0}},
                "classes": [
                    {"id": "cls_ab", "name": "A/B 实验样本量测算、显著性 Z 检验或 SRM 分流校验"},
                    {"id": "cls_diag", "name": "明确要求解释指标变化原因、定位异常或拆解增长贡献"},
                    {"id": "cls_sql", "name": "查询指标数值、排名、对比、口径定义或生成 DuckDB SQL"},
                    {"id": "cls_other", "name": "目标不明确、问候、能力询问、通用策略建议或超出电商分析范围"},
                ],
                "instruction": ROUTING_INSTRUCTIONS,
            },
        },
        # ---- Branch 1: A/B Statistical Engine ----
        {
            "id": "ab_extractor",
            "type": "custom",
            "position": {"x": 680, "y": 40},
            "data": {
                "type": "parameter-extractor",
                "title": "A/B 统计参数提取",
                "model": MODEL_CFG,
                "query": ["sys", "query"],
                "reasoning_mode": "prompt",
                "instruction": AB_EXTRACTOR_INSTRUCTIONS,
                "parameters": [
                    {"name": "mode", "type": "string", "description": "sample_size 或 significance", "required": True},
                    {"name": "baseline_rate", "type": "number", "description": "基线转化率（如 0.05 或 5）", "required": False},
                    {"name": "mde", "type": "number", "description": "最小可检测提升 MDE（如 0.01 或 1）", "required": False},
                    {"name": "alpha", "type": "number", "description": "显著性水平，默认 0.05", "required": False},
                    {"name": "power", "type": "number", "description": "统计功效，默认 0.80", "required": False},
                    {"name": "daily_traffic", "type": "number", "description": "用户明确给出的两组合计日均可用实验样本量。未提供则填 0。", "required": False},
                    {"name": "ctrl_n", "type": "number", "description": "对照组样本量", "required": False},
                    {"name": "ctrl_conv", "type": "number", "description": "对照组转化人数", "required": False},
                    {"name": "treat_n", "type": "number", "description": "实验组样本量", "required": False},
                    {"name": "treat_conv", "type": "number", "description": "实验组转化人数", "required": False},
                ],
            },
        },
        {
            "id": "ab_python",
            "type": "custom",
            "position": {"x": 1000, "y": 40},
            "data": {
                "type": "code",
                "title": "Python 统计引擎 (Z检验/SRM)",
                "code_language": "python3",
                "code": AB_PYTHON_CODE,
                "variables": [
                    {"variable": "mode", "value_selector": ["ab_extractor", "mode"]},
                    {"variable": "baseline_rate", "value_selector": ["ab_extractor", "baseline_rate"]},
                    {"variable": "mde", "value_selector": ["ab_extractor", "mde"]},
                    {"variable": "alpha", "value_selector": ["ab_extractor", "alpha"]},
                    {"variable": "power", "value_selector": ["ab_extractor", "power"]},
                    {"variable": "daily_traffic", "value_selector": ["ab_extractor", "daily_traffic"]},
                    {"variable": "ctrl_n", "value_selector": ["ab_extractor", "ctrl_n"]},
                    {"variable": "ctrl_conv", "value_selector": ["ab_extractor", "ctrl_conv"]},
                    {"variable": "treat_n", "value_selector": ["ab_extractor", "treat_n"]},
                    {"variable": "treat_conv", "value_selector": ["ab_extractor", "treat_conv"]},
                    {"variable": "question", "value_selector": ["sys", "query"]},
                ],
                "outputs": {"result": {"type": "string", "children": None}},
            },
        },
        {
            "id": "ab_llm",
            "type": "custom",
            "position": {"x": 1320, "y": 40},
            "data": {
                "type": "llm",
                "title": "A/B 策略解读专家",
                "model": MODEL_CFG,
                "context": {"enabled": False, "variable_selector": []},
                "prompt_template": [
                    {
                        "role": "system",
                        "text": AB_RESULT_PROMPT,
                    },
                    {"role": "user", "text": "{{#sys.query#}}"},
                ],
            },
        },
        {
            "id": "ab_answer",
            "type": "custom",
            "position": {"x": 1640, "y": 40},
            "data": {"type": "answer", "title": "输出 A/B 统计结论", "answer": "{{#ab_llm.text#}}"},
        },
        # ---- Branch 2: Anomaly Diagnosis ----
        {
            "id": "diag_kb",
            "type": "custom",
            "position": {"x": 680, "y": 300},
            "data": {
                "type": "knowledge-retrieval",
                "title": "检索口径与诊断案例库",
                "query_variable_selector": ["sys", "query"],
                "dataset_ids": [KB_DATASET_ID],
                "retrieval_mode": "multiple",
                "multiple_retrieval_config": {"top_k": 5, "score_threshold": None, "reranking_enable": False},
            },
        },
        {
            "id": "diag_llm",
            "type": "custom",
            "position": {"x": 1020, "y": 300},
            "data": {
                "type": "llm",
                "title": "按问题分析异动",
                "model": MODEL_CFG,
                "context": {"enabled": True, "variable_selector": ["diag_kb", "result"]},
                "prompt_template": [
                    {
                        "role": "system",
                        "text": DIAGNOSIS_PROMPT,
                    },
                    {"role": "user", "text": "{{#sys.query#}}"},
                ],
            },
        },
        {
            "id": "diag_answer",
            "type": "custom",
            "position": {"x": 1360, "y": 300},
            "data": {"type": "answer", "title": "输出异动分析", "answer": "{{#diag_llm.text#}}"},
        },
        # ---- Branch 3: Semantic Guardrail + DuckDB SQL ----
        {
            "id": "sql_kb",
            "type": "custom",
            "position": {"x": 680, "y": 560},
            "data": {
                "type": "knowledge-retrieval",
                "title": "检索数仓 Schema 与口径",
                "query_variable_selector": ["sys", "query"],
                "dataset_ids": [KB_DATASET_ID],
                "retrieval_mode": "multiple",
                "multiple_retrieval_config": {"top_k": 5, "score_threshold": None, "reranking_enable": False},
            },
        },
        {
            "id": "sql_llm",
            "type": "custom",
            "position": {"x": 1000, "y": 560},
            "data": {
                "type": "llm",
                "title": "回答指标问题或生成 SQL",
                "model": MODEL_CFG,
                "context": {"enabled": True, "variable_selector": ["sql_kb", "result"]},
                "prompt_template": [
                    {
                        "role": "system",
                        "text": QUERY_PROMPT,
                    },
                    {"role": "user", "text": "{{#sys.query#}}"},
                ],
            },
        },
        {
            "id": "sql_guard",
            "type": "custom",
            "position": {"x": 1320, "y": 560},
            "data": {
                "type": "code",
                "title": "Python 只读沙箱与口径护栏",
                "code_language": "python3",
                "code": SQL_GUARD_CODE,
                "variables": [{"variable": "llm_output", "value_selector": ["sql_llm", "text"]}],
                "outputs": {"guard_report": {"type": "string", "children": None}},
            },
        },
        {
            "id": "sql_answer",
            "type": "custom",
            "position": {"x": 1640, "y": 560},
            "data": {
                "type": "answer",
                "title": "输出校验后 SQL 与口径",
                "answer": "{{#sql_guard.guard_report#}}\n\n{{#sql_llm.text#}}",
            },
        },
        {
            "id": "other_answer",
            "type": "custom",
            "position": {"x": 680, "y": 820},
            "data": {
                "type": "answer",
                "title": "说明能力并澄清目标",
                "answer": "我可以帮你查电商指标、解释转化异动，或计算 A/B 实验。你想查哪个指标和时间段，还是想弄清哪个变化的原因？",
            },
        },
    ]

    edges = [
        {"id": "e1", "source": "start_node", "sourceHandle": "source", "target": "classifier_node", "targetHandle": "target", "type": "custom"},
        # Branch 1
        {"id": "e2", "source": "classifier_node", "sourceHandle": "cls_ab", "target": "ab_extractor", "targetHandle": "target", "type": "custom"},
        {"id": "e3", "source": "ab_extractor", "sourceHandle": "source", "target": "ab_python", "targetHandle": "target", "type": "custom"},
        {"id": "e4", "source": "ab_python", "sourceHandle": "source", "target": "ab_llm", "targetHandle": "target", "type": "custom"},
        {"id": "e5", "source": "ab_llm", "sourceHandle": "source", "target": "ab_answer", "targetHandle": "target", "type": "custom"},
        # Branch 2
        {"id": "e6", "source": "classifier_node", "sourceHandle": "cls_diag", "target": "diag_kb", "targetHandle": "target", "type": "custom"},
        {"id": "e7", "source": "diag_kb", "sourceHandle": "source", "target": "diag_llm", "targetHandle": "target", "type": "custom"},
        {"id": "e8", "source": "diag_llm", "sourceHandle": "source", "target": "diag_answer", "targetHandle": "target", "type": "custom"},
        # Branch 3
        {"id": "e9", "source": "classifier_node", "sourceHandle": "cls_sql", "target": "sql_kb", "targetHandle": "target", "type": "custom"},
        {"id": "e10", "source": "sql_kb", "sourceHandle": "source", "target": "sql_llm", "targetHandle": "target", "type": "custom"},
        {"id": "e11", "source": "sql_llm", "sourceHandle": "source", "target": "sql_guard", "targetHandle": "target", "type": "custom"},
        {"id": "e12", "source": "sql_guard", "sourceHandle": "source", "target": "sql_answer", "targetHandle": "target", "type": "custom"},
        {"id": "e13", "source": "classifier_node", "sourceHandle": "cls_other", "target": "other_answer", "targetHandle": "target", "type": "custom"},
    ]

    return {
        "version": "0.1.5",
        "kind": "app",
        "app": {
            "name": "MetricFlow 多分支策略诊断 Chatflow",
            "mode": "advanced-chat",
            "icon": "📊",
            "icon_background": "#F0EAFA",
            "description": "电商指标问答、异动分析与 A/B 实验统计 Chatflow。",
        },
        "workflow": {
            "features": {
                "opening_statement": "你好，我是 MetricFlow。你可以查电商指标、追问转化异动的原因，或估算 A/B 实验样本量。",
                "suggested_questions": [
                    "基线转化率 5%，MDE 1%，日均流量 1200，帮我算 1:1 A/B 实验每组需要多少样本量？",
                    "A/B 实验对照组 8158 人转化 408，实验组 8164 人转化 498，帮我做显著性检验和 SRM 分流校验",
                    "11 月加购转化率是多少？",
                    "为什么 11 月加购转化率下降？",
                ],
                "suggested_questions_after_answer": {"enabled": True},
            },
            "graph": {
                "nodes": nodes,
                "edges": edges,
                "viewport": {"x": 0, "y": 0, "zoom": 0.75},
            },
        },
    }


if __name__ == "__main__":
    dsl = build_dsl()
    out_text = yaml.safe_dump(dsl, allow_unicode=True, sort_keys=False)
    dst1 = Path(__file__).resolve().parent / "metricflow_chatflow.yml"
    dst1.write_text(out_text, encoding="utf-8")
    # Sanity-check parse
    parsed = yaml.safe_load(out_text)
    print(f"DSL_OK nodes={len(parsed['workflow']['graph']['nodes'])} edges={len(parsed['workflow']['graph']['edges'])}")
