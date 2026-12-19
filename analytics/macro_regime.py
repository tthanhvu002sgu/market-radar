"""
Transparent Macro Regime Assessment for SPX.

Evaluates 4 pillars from stored macro indicators:
1. Inflation pressure (Core PCE / Core CPI vs 2% target & direction)
2. Rates & Credit stress (US10Y level, 10Y-2Y curve, HY Credit Spread)
3. Labor & Growth health (Unemployment, Jobless Claims, Real GDP)
4. Market Stress / Cross-Asset (VIX)
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def _val(by_key: Dict[str, Dict[str, Any]], key: str) -> Optional[float]:
    item = by_key.get(key)
    if not item:
        return None
    v = item.get("value")
    return float(v) if v is not None else None


def _delta(by_key: Dict[str, Dict[str, Any]], key: str) -> Optional[float]:
    item = by_key.get(key)
    if not item:
        return None
    d = item.get("delta")
    return float(d) if d is not None else None


def evaluate_macro_regime(indicators: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Produce a concise, transparent SPX macro backdrop summary.
    Returns dict with keys: label, badge_bg, badge_fg, score, summary, drivers.
    """
    by_key = {item["key"]: item for item in indicators if item.get("value") is not None}
    if not by_key:
        return {
            "label": "Chưa có dữ liệu vĩ mô",
            "badge_bg": "#F7F6F3",
            "badge_fg": "#787774",
            "score": 0,
            "summary": "Chưa tải dữ liệu vĩ mô. Bấm 'Làm mới vĩ mô' để đồng bộ từ FRED & Yahoo Finance.",
            "drivers": [],
        }

    score = 0
    drivers: List[str] = []

    # 1. Volatility / Market Stress (VIX)
    vix = _val(by_key, "vix")
    if vix is not None:
        if vix < 16.0:
            score += 1
            drivers.append(f"VIX thấp ({vix:.1f}) → tâm lý ổn định")
        elif vix >= 25.0:
            score -= 2
            drivers.append(f"VIX cao ({vix:.1f}) → biến động & phòng hộ mạnh")
        elif vix >= 20.0:
            score -= 1
            drivers.append(f"VIX nâng cao ({vix:.1f}) → thị trường thận trọng")

    # 2. Credit Stress (HY Spread)
    hy = _val(by_key, "hy_spread")
    if hy is not None:
        if hy < 3.5:
            score += 1
            drivers.append(f"HY Spread hẹp ({hy:.2f}%) → tín dụng lành mạnh")
        elif hy >= 5.0:
            score -= 2
            drivers.append(f"HY Spread rộng ({hy:.2f}%) → căng thẳng tín dụng")
        elif hy >= 4.2:
            score -= 1
            drivers.append(f"HY Spread tăng ({hy:.2f}%) → rủi ro tín dụng nhích lên")

    # 3. Inflation (Core PCE preferred, fallback Core CPI)
    core_pce = _val(by_key, "core_pce_yoy")
    core_cpi = _val(by_key, "core_cpi_yoy")
    inf_val = core_pce if core_pce is not None else core_cpi
    inf_name = "Core PCE" if core_pce is not None else "Core CPI"
    inf_delta = _delta(by_key, "core_pce_yoy" if core_pce is not None else "core_cpi_yoy")
    if inf_val is not None:
        if inf_val <= 2.5:
            score += 1
            drivers.append(f"{inf_name} hạ nhiệt ({inf_val:.2f}%) → thuận lợi cho Fed")
        elif inf_val >= 3.3 or (inf_val > 2.8 and inf_delta is not None and inf_delta > 0.1):
            score -= 1
            drivers.append(f"{inf_name} còn cao ({inf_val:.2f}%) → áp lực giữ lãi suất")

    # 4. Labor & Growth
    claims = _val(by_key, "jobless_claims")
    gdp = _val(by_key, "gdp_qoq")
    if claims is not None:
        if claims <= 235.0:
            score += 1
            drivers.append(f"Jobless Claims thấp ({claims:.0f}K) → lao động vững")
        elif claims >= 275.0:
            score -= 1
            drivers.append(f"Jobless Claims tăng ({claims:.0f}K) → lao động suy yếu")

    if gdp is not None:
        if gdp >= 1.5:
            score += 1
            drivers.append(f"GDP thực +{gdp:.1f}% → nền tảng EPS tích cực")
        elif gdp < 0.0:
            score -= 2
            drivers.append(f"GDP thực âm ({gdp:.1f}%) → cảnh báo suy thoái")

    # 5. Rates pressure (US10Y)
    us10y = _val(by_key, "us10y")
    if us10y is not None and us10y >= 4.75:
        score -= 1
        drivers.append(f"US10Y cao ({us10y:.2f}%) → áp lực định giá P/E")

    # Map score to regime label
    if score >= 2:
        label = "Thuận lợi (Risk-On)"
        badge_bg, badge_fg = "#EDF3EC", "#346538"
        summary = "Bối cảnh vĩ mô đang hỗ trợ tích cực cho SPX (tín dụng ổn định, biến động thấp hoặc tăng trưởng/lạm phát cân bằng)."
    elif score <= -2:
        label = "Thận trọng (Áp lực vĩ mô)"
        badge_bg, badge_fg = "#FDEBEC", "#9F2F2D"
        summary = "Nhiều yếu tố vĩ mô đang tạo lực cản lên SPX (biến động, lãi suất/lạm phát hoặc rủi ro tăng trưởng). Ưu tiên quản trị rủi ro."
    else:
        label = "Trung tính / Giằng co"
        badge_bg, badge_fg = "#FBF3DB", "#956400"
        summary = "Các động lực vĩ mô đang đan xen giữa hỗ trợ và áp lực; SPX dễ nhạy cảm quanh các ngày công bố CPI, PCE, NFP và FOMC."

    return {
        "label": label,
        "badge_bg": badge_bg,
        "badge_fg": badge_fg,
        "score": score,
        "summary": summary,
        "drivers": drivers[:5],
    }
