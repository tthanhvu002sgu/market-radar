"""
Macro & SPX Context Block for the Market ("Thị trường") page.

Displays US macro indicators (FRED + Yahoo Finance), SPX macro regime summary,
upcoming FRED release calendar, and rich per-indicator tooltips explaining:
- What the indicator is & how it affects SPX
- Release schedule & frequency
- Latest data period, system sync time, and next scheduled release date
"""
from __future__ import annotations

import html
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st

from analytics.macro_regime import evaluate_macro_regime
from config.settings import DB_PATH
from providers.macro_provider import (
    MACRO_GROUPS,
    MACRO_INDICATOR_SPECS,
    SPEC_BY_KEY,
    MacroProvider,
)
from storage.repository import MarketRadarRepository


def _macro_file_sig(path: Path) -> Tuple[int, int]:
    try:
        s = path.stat()
        return (s.st_mtime_ns, s.st_size)
    except OSError:
        return (0, 0)


@st.cache_data(ttl=60, show_spinner=False)
def _load_macro_data_cached(
    cache_key: Tuple[str, Tuple[int, int], Tuple[int, int]],
    db_path_str: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    r = MarketRadarRepository(Path(db_path_str))
    return r.get_macro_indicators(), r.get_macro_releases()


def _load_macro_data(repo: Optional[Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if repo is None:
        return [], []
    if isinstance(repo, MarketRadarRepository):
        db_path = Path(repo.db_path or DB_PATH).resolve()
        wal_path = Path(f"{db_path}-wal")
        key = (str(db_path), _macro_file_sig(db_path), _macro_file_sig(wal_path))
        return _load_macro_data_cached(key, str(db_path))
    return repo.get_macro_indicators(), repo.get_macro_releases()

CORE_SPX_KEYS = [
    "fed_funds",
    "us10y",
    "yield_curve_10y2y",
    "core_pce_yoy",
    "cpi_yoy",
    "nfp_change",
    "jobless_claims",
    "vix",
]

INVERSE_DELTA_KEYS = {
    "fed_funds",
    "us10y",
    "us02y",
    "hy_spread",
    "cpi_yoy",
    "core_cpi_yoy",
    "core_pce_yoy",
    "ppi_yoy",
    "unemployment_rate",
    "avg_hourly_earnings",
    "jobless_claims",
    "vix",
    "dxy",
}

NORMAL_DELTA_KEYS = {
    "yield_curve_10y2y",
    "nfp_change",
    "jolts",
    "gdp_qoq",
    "retail_sales_mom",
    "umich_sentiment",
}


def format_indicator_value(rec: Dict[str, Any]) -> str:
    val = rec.get("value")
    if val is None:
        return "N/A"
    unit = rec.get("unit", "")
    key = rec.get("key", "")
    if unit == "%":
        if key in ("yield_curve_10y2y", "gdp_qoq", "retail_sales_mom"):
            return f"{val:+.2f}%"
        return f"{val:.2f}%"
    if unit == "K":
        if key == "nfp_change":
            return f"{val:+.0f}K"
        return f"{val:.0f}K"
    if unit == "M":
        return f"{val:.2f}M"
    if unit == "pts":
        return f"{val:.2f}"
    return f"{val:.2f}{unit}"


def format_indicator_delta(rec: Dict[str, Any]) -> Optional[str]:
    delta = rec.get("delta")
    if delta is None:
        return None
    scale = float(rec.get("delta_scale") or 1.0)
    d_unit = rec.get("delta_unit") or ""
    scaled = delta * scale
    if d_unit == "bps":
        base = f"{scaled:+.0f} bps"
    elif d_unit == "K":
        base = f"{scaled:+.0f}K"
    elif d_unit == "M":
        base = f"{scaled:+.2f}M"
    elif d_unit == "% pts":
        base = f"{scaled:+.2f} pts"
    else:
        base = f"{scaled:+.2f}"

    sec_val = rec.get("secondary_value")
    sec_label = rec.get("secondary_label")
    if sec_val is not None and sec_label:
        base += f" ({sec_label} {sec_val:+.2f}%)"
    return base


def build_indicator_tooltip(
    rec: Dict[str, Any],
    spec: Optional[Dict[str, Any]] = None,
    has_api_key: bool = False,
) -> str:
    """Build structured Vietnamese tooltip: what it is, SPX impact, schedule, and update timestamps."""
    s = spec or SPEC_BY_KEY.get(rec.get("key", ""), {})
    desc = s.get("description", "Chỉ số kinh tế vĩ mô Mỹ.")
    impact = s.get("spx_impact", "Tác động đến kỳ vọng lãi suất và lợi nhuận của S&P 500.")
    schedule = s.get("schedule_label", "Cập nhật định kỳ theo lịch công bố chính thức.")

    obs_date = rec.get("observation_date") or "N/A"
    last_rel = rec.get("last_release_date")
    next_rel = rec.get("next_release_date")
    fetched_at = rec.get("fetched_at") or "Chưa đồng bộ"
    source = rec.get("source") or "FRED"

    lines = [
        f"**Nó là gì:** {desc}",
        f"**Tác động SPX:** {impact}",
        f"**Lịch cập nhật:** {schedule}",
        "**Cập nhật lúc nào:**",
        f"- Kỳ dữ liệu mới nhất: `{obs_date}`",
    ]
    if last_rel:
        lines.append(f"- Ngày công bố gần nhất: `{last_rel}`")
    if next_rel:
        lines.append(f"- Công bố tiếp theo (FRED): `{next_rel}`")
    elif has_api_key:
        lines.append("- Công bố tiếp theo: Chưa tải được lịch từ FRED (bấm **Làm mới vĩ mô** hoặc kiểm tra log).")
    else:
        lines.append("- Công bố tiếp theo: Cần cấu hình `FRED_API_KEY` (miễn phí) để tự động tải lịch.")
    lines.append(f"- Đồng bộ hệ thống: `{fetched_at}` · Nguồn: `{source}`")
    return "\n\n".join(lines[:3]) + "\n\n" + "\n".join(lines[3:])


def _delta_color_for(key: str) -> str:
    if key in INVERSE_DELTA_KEYS:
        return "inverse"
    if key in NORMAL_DELTA_KEYS:
        return "normal"
    return "off"


def _render_indicator_grid(
    records: List[Dict[str, Any]],
    cols_per_row: int = 4,
    has_api_key: bool = False,
) -> None:
    if not records:
        st.info("Chưa có dữ liệu cho nhóm chỉ số này.")
        return

    for start in range(0, len(records), cols_per_row):
        row_items = records[start : start + cols_per_row]
        cols = st.columns(cols_per_row)
        for idx, rec in enumerate(row_items):
            spec = SPEC_BY_KEY.get(rec["key"], {})
            val_str = format_indicator_value(rec)
            delta_str = format_indicator_delta(rec)
            tooltip = build_indicator_tooltip(rec, spec, has_api_key=has_api_key)
            obs_date = rec.get("observation_date") or "N/A"
            next_rel = rec.get("next_release_date")

            with cols[idx]:
                st.metric(
                    label=rec.get("label") or spec.get("label", rec["key"]),
                    value=val_str,
                    delta=delta_str,
                    delta_color=_delta_color_for(rec["key"]),
                    help=tooltip,
                )
                meta_parts = [f"Kỳ {obs_date}"]
                if next_rel:
                    meta_parts.append(f"Tiếp: {next_rel}")
                st.markdown(
                    f'<div style="font-size: 11.5px; color: #8C8B85; font-family: \'Geist Mono\', monospace; margin-top: -10px; margin-bottom: 10px; padding-left: 2px;">'
                    f'{" &middot; ".join(html.escape(p) for p in meta_parts)}'
                    f"</div>",
                    unsafe_allow_html=True,
                )


def _render_upcoming_releases_strip(releases: List[Dict[str, Any]], has_api_key: bool) -> None:
    today = date.today()
    upcoming = [
        r for r in releases
        if r.get("next_release_date") and r["next_release_date"] >= today.isoformat()
    ]
    # Deduplicate and keep key macro events (exclude daily H.15 rate feed from calendar strip)
    upcoming = [r for r in upcoming if r.get("release_id") != 18][:7]

    if upcoming:
        pills: List[str] = []
        for r in upcoming:
            d_str = r["next_release_date"]
            try:
                days_left = (date.fromisoformat(d_str) - today).days
                day_tag = "Hôm nay" if days_left == 0 else (f"Còn {days_left}d" if days_left > 0 else "")
            except ValueError:
                day_tag = ""
            name_esc = html.escape(r.get("release_name", ""))
            tag_html = (
                f' <span style="color: #956400; font-weight: 600;">({day_tag})</span>'
                if day_tag
                else ""
            )
            pills.append(
                f'<span style="display: inline-block; background: #F7F6F3; border: 1px solid #EAEAEA; border-radius: 4px; padding: 3px 8px; margin: 2px 4px 2px 0; font-size: 12px; color: #2F3437;">'
                f'<b>{name_esc}</b>: <span style="font-family: \'Geist Mono\', monospace;">{html.escape(d_str)}</span>{tag_html}'
                f"</span>"
            )
        st.markdown(
            f'<div style="background: #FFFFFF; border: 1px solid #EAEAEA; border-radius: 6px; padding: 10px 14px; margin-bottom: 14px;">'
            f'<div style="font-size: 11.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #787774; margin-bottom: 6px;">📅 Lịch công bố vĩ mô sắp tới (FRED Calendar)</div>'
            f'<div>{"".join(pills)}</div>'
            f"</div>",
            unsafe_allow_html=True,
        )
    elif not has_api_key:
        st.caption(
            "💡 Đang tải dữ liệu vĩ mô qua FRED CSV công khai (miễn phí). Thêm `FRED_API_KEY` (miễn phí tại fred.stlouisfed.org) vào `.env` hoặc GitHub Secrets để tự động hiển thị lịch ngày công bố sắp tới."
        )


def render_macro_section(repo: Optional[Any] = None) -> None:
    """Render the Macro & SPX Context block directly inside the Market ('Thị trường') page."""
    st.markdown("<div style='height: 16px;'></div>", unsafe_allow_html=True)

    provider = MacroProvider()
    indicators, releases = _load_macro_data(repo)

    # Auto-bootstrap once per session if DB has no macro data yet
    if not indicators and not st.session_state.get("_macro_auto_attempted"):
        st.session_state["_macro_auto_attempted"] = True
        with st.spinner("Đang đồng bộ dữ liệu vĩ mô Mỹ (FRED & Yahoo Finance)..."):
            fetched_ind, fetched_rel = provider.fetch_all()
            st.session_state["_macro_last_error"] = provider.last_error
            if fetched_ind:
                indicators = fetched_ind
                releases = fetched_rel
                if repo is not None:
                    try:
                        repo.save_macro_data(fetched_ind, fetched_rel)
                        _load_macro_data_cached.clear()
                    except Exception:
                        pass

    # Header row + manual refresh button
    hdr_col, btn_col = st.columns([5, 1.3])
    with hdr_col:
        st.markdown(
            '<div class="editorial-hero">Bối cảnh vĩ mô &amp; SPX</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="editorial-sub" style="margin-bottom: 10px;">Chỉ số kinh tế Mỹ từ FRED và Yahoo Finance. Di chuột vào biểu tượng (?) trên từng chỉ số để xem giải thích và lịch công bố.</div>',
            unsafe_allow_html=True,
        )
    with btn_col:
        st.markdown("<div style='height: 4px;'></div>", unsafe_allow_html=True)
        if st.button("Làm mới vĩ mô", key="btn_refresh_macro", use_container_width=True):
            with st.spinner("Đang tải dữ liệu vĩ mô mới nhất từ FRED & Yahoo Finance..."):
                fetched_ind, fetched_rel = provider.fetch_all()
                st.session_state["_macro_last_error"] = provider.last_error
                if fetched_ind and repo is not None:
                    repo.save_macro_data(fetched_ind, fetched_rel)
                    _load_macro_data_cached.clear()
                st.rerun()

    # Regime summary banner
    regime = evaluate_macro_regime(indicators)
    fetched_at = next((i.get("fetched_at") for i in indicators if i.get("fetched_at")), None)
    sync_html = (
        f'<span style="font-family: \'Geist Mono\', monospace; font-size: 11.5px; color: #787774;">Đồng bộ: {html.escape(fetched_at)}</span>'
        if fetched_at
        else ""
    )
    drivers_html = ""
    if regime["drivers"]:
        driver_pills = " &bull; ".join(html.escape(d) for d in regime["drivers"])
        drivers_html = f'<div style="margin-top: 6px; font-size: 12.5px; color: #55534E;">{driver_pills}</div>'

    st.markdown(
        f'<div style="background-color: #FFFFFF; border: 1px solid #EAEAEA; border-left: 3px solid {regime["badge_fg"]}; border-radius: 6px; padding: 12px 16px; margin-bottom: 12px;">'
        f'<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 4px;">'
        f'<div><span style="font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #787774; margin-right: 8px;">Trạng thái Vĩ mô:</span>'
        f'<span style="background: {regime["badge_bg"]}; color: {regime["badge_fg"]}; font-size: 12px; font-weight: 600; padding: 2px 8px; border-radius: 9999px;">{html.escape(regime["label"])}</span></div>'
        f'{sync_html}'
        f'</div>'
        f'<div style="font-size: 13.5px; color: #2F3437; line-height: 1.55;">{html.escape(regime["summary"])}</div>'
        f'{drivers_html}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Upcoming FRED release calendar strip
    _render_upcoming_releases_strip(releases, has_api_key=provider.has_api_key)

    # Diagnostic banner when FRED data is unavailable or last refresh failed
    last_macro_error = st.session_state.get("_macro_last_error")
    unavailable_fred = [
        i for i in indicators
        if i.get("value") is None and SPEC_BY_KEY.get(i.get("key", ""), {}).get("source_type") == "fred"
    ]
    if last_macro_error:
        key_state = f"đã phát hiện ({len(provider.api_key)} ký tự)" if provider.has_api_key else "chưa phát hiện trong env"
        st.warning(f"Chẩn đoán FRED (`FRED_API_KEY`: {key_state}) — {last_macro_error}")
    elif unavailable_fred:
        key_state = f"đã phát hiện ({len(provider.api_key)} ký tự)" if provider.has_api_key else "chưa phát hiện trong env"
        st.caption(
            f"⚠️ Có {len(unavailable_fred)} chỉ số FRED chưa có dữ liệu (`FRED_API_KEY`: {key_state}). "
            "Bấm **Làm mới vĩ mô** để thử lại và xem lỗi chi tiết."
        )

    if not indicators:
        st.info("Chưa có dữ liệu vĩ mô trong cơ sở dữ liệu. Hãy bấm **🔄 Làm mới vĩ mô** ở góc phải.")
        return

    # Order indicators canonically by spec
    by_key = {item["key"]: item for item in indicators}
    ordered_all = [by_key[s["key"]] for s in MACRO_INDICATOR_SPECS if s["key"] in by_key]
    core_items = [by_key[k] for k in CORE_SPX_KEYS if k in by_key]

    tab_labels = ["⭐ Cốt lõi SPX"] + [label for _, label in MACRO_GROUPS]
    tabs = st.tabs(tab_labels)

    with tabs[0]:
        _render_indicator_grid(core_items, cols_per_row=4, has_api_key=provider.has_api_key)

    for idx, (g_key, _) in enumerate(MACRO_GROUPS, start=1):
        with tabs[idx]:
            group_items = [item for item in ordered_all if item.get("group_key") == g_key]
            _render_indicator_grid(group_items, cols_per_row=4, has_api_key=provider.has_api_key)

    st.caption(
        "Ghi chú nguồn dữ liệu: Số liệu vĩ mô từ FRED (Federal Reserve Bank of St. Louis) & Yahoo Finance ($0). "
        "ISM PMI và CB Consumer Confidence có bản quyền nên được thay thế bằng chỉ báo tương đương trên FRED (UMich Sentiment, GDP, Retail Sales, Lao động & Lạm phát)."
    )
