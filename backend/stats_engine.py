"""Deterministic statistical engine for A/B sample size, Z-test significance, and SRM checks."""
from __future__ import annotations

import math


def _norm_ppf(p: float) -> float:
    """Acklam's rational approximation for the inverse standard normal CDF (accurate to ~1e-9)."""
    if p <= 0.0 or p >= 1.0:
        raise ValueError("Probability p must be strictly between 0 and 1.")
    a = [
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    ]
    b = [
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    ]
    c = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    ]
    d = [
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    ]
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    q = p - 0.5
    r = q * q
    return (
        (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
    ) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def calc_ab_sample_size(
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    power: float = 0.80,
    daily_traffic: int = 2000,
) -> dict:
    p1 = baseline_rate
    p2 = baseline_rate + mde
    if not (0 < p1 < 1 and 0 < p2 < 1 and mde != 0):
        raise ValueError("基线转化率与目标转化率需在 (0, 1) 之间且 MDE 不为 0。")
    z_alpha = _norm_ppf(1.0 - alpha / 2.0)
    z_beta = _norm_ppf(power)
    p_bar = 0.5 * (p1 + p2)
    numerator = (
        z_alpha * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
        + z_beta * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    ) ** 2
    n_per_group = math.ceil(numerator / ((p2 - p1) ** 2))
    total_n = n_per_group * 2
    est_days = math.ceil(total_n / max(daily_traffic, 1))
    return {
        "baseline_rate": round(p1, 6),
        "target_rate": round(p2, 6),
        "mde_pp": round(mde * 100.0, 2),
        "relative_lift_pct": round((mde / p1) * 100.0, 2),
        "alpha": alpha,
        "power": power,
        "n_per_group": n_per_group,
        "total_sample": total_n,
        "estimated_days": est_days,
    }


def calc_ab_significance(
    ctrl_n: int,
    ctrl_conv: int,
    treat_n: int,
    treat_conv: int,
    alpha: float = 0.05,
) -> dict:
    if ctrl_n <= 0 or treat_n <= 0:
        raise ValueError("样本量必须大于 0。")
    if ctrl_conv < 0 or treat_conv < 0 or ctrl_conv > ctrl_n or treat_conv > treat_n:
        raise ValueError("转化人数不能小于 0 或大于组内样本量。")

    p1 = ctrl_conv / ctrl_n
    p2 = treat_conv / treat_n
    diff = p2 - p1
    rel_lift = (diff / p1 * 100.0) if p1 > 0 else 0.0

    p_pool = (ctrl_conv + treat_conv) / (ctrl_n + treat_n)
    se_pool = math.sqrt(max(p_pool * (1.0 - p_pool) * (1.0 / ctrl_n + 1.0 / treat_n), 1e-12))
    z_score = diff / se_pool
    p_value = 2.0 * (1.0 - _norm_cdf(abs(z_score)))

    se_unpooled = math.sqrt(max(p1 * (1.0 - p1) / ctrl_n + p2 * (1.0 - p2) / treat_n, 1e-12))
    z_crit = _norm_ppf(1.0 - alpha / 2.0)
    ci_low = diff - z_crit * se_unpooled
    ci_high = diff + z_crit * se_unpooled

    # SRM check (1:1 expected split, chi-square with df=1 -> equivalent to Z^2)
    total_n = ctrl_n + treat_n
    expected = total_n / 2.0
    chi2_srm = ((ctrl_n - expected) ** 2 + (treat_n - expected) ** 2) / expected
    srm_p_value = 2.0 * (1.0 - _norm_cdf(math.sqrt(chi2_srm)))

    return {
        "ctrl_rate_pct": round(p1 * 100.0, 3),
        "treat_rate_pct": round(p2 * 100.0, 3),
        "abs_diff_pp": round(diff * 100.0, 3),
        "rel_lift_pct": round(rel_lift, 2),
        "z_score": round(z_score, 4),
        "p_value": round(p_value, 6),
        "significant": p_value < alpha,
        "ci_95_pp": [round(ci_low * 100.0, 3), round(ci_high * 100.0, 3)],
        "srm_chi2": round(chi2_srm, 4),
        "srm_p_value": round(srm_p_value, 6),
        "srm_ok": srm_p_value >= 0.01,
    }
