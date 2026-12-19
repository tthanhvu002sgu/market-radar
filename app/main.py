import sys
from pathlib import Path
from typing import Tuple

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import streamlit as st
import pandas as pd
from config.settings import DB_PATH, RULE_VERSION
from storage.database import get_connection
from storage.repository import MarketRadarRepository
from app.navigation import build_nav_groups, get_group_for_page, resolve_initial_page
from analytics.market_calendar import get_market_status_now, compute_session_age

# Page config
st.set_page_config(
    page_title="Market Radar | S&P 500",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Non-blocking webfont links + Minimalist Editorial Design System: 1 font family (tabular-nums), 3 body sizes, warm monochrome + ink
st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&display=swap">
<style>

    :root {
        --bg-canvas: #FBFBFA;
        --bg-surface: #FFFFFF;
        --bg-subtle: #F4F3F0;
        --bg-sidebar: #F7F6F3;
        --border-default: #E6E4DF;
        --border-strong: #CFCBC3;
        --text-primary: #14171A;
        --text-body: #2C3035;
        --text-muted: #5C6066;
        --accent-ink: #14171A;
        --status-ok: #265936;
        --status-ok-bg: #EDF4EF;
        --status-warn: #7A5400;
        --status-warn-bg: #FBF4E1;
        --status-err: #9A2B2B;
        --status-err-bg: #FCEEEF;
        --text-lg: 18px;
        --text-base: 14.5px;
        --text-sm: 13px;
        --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
    }

    html, body, [class*="css"], .stApp {
        font-family: 'Geist', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        color: var(--text-body);
        background-color: var(--bg-canvas);
        font-variant-numeric: tabular-nums;
    }

    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1320px !important;
    }

    /* Typography scale: brand/page h1 exempt; body locked to 3 sizes */
    .mr-brand {
        font-size: 20px;
        font-weight: 700;
        letter-spacing: -0.025em;
        line-height: 1.2;
        color: var(--text-primary);
        margin: 0 0 2px 0;
    }

    .mr-brand-meta {
        font-size: var(--text-sm);
        color: var(--text-muted);
        margin: 0 0 18px 0;
    }

    .mr-page-header {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: 16px;
        flex-wrap: wrap;
        border-bottom: 1px solid var(--border-default);
        padding-bottom: 12px;
        margin-bottom: 18px;
    }

    .mr-page-title {
        font-size: 26px;
        font-weight: 600;
        letter-spacing: -0.025em;
        line-height: 1.2;
        color: var(--text-primary);
        margin: 0;
    }

    .mr-header-meta {
        font-size: var(--text-sm);
        color: var(--text-muted);
        line-height: 1.4;
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
    }

    .mr-status-inline {
        font-size: var(--text-sm);
        font-weight: 500;
        padding: 1px 8px;
        border-radius: 4px;
    }

    .editorial-hero {
        font-family: 'Geist', -apple-system, sans-serif;
        font-size: var(--text-lg) !important;
        font-weight: 600;
        letter-spacing: -0.015em;
        line-height: 1.3;
        color: var(--text-primary);
        margin: 4px 0 4px 0;
    }

    .editorial-sub {
        font-size: var(--text-base) !important;
        color: var(--text-muted);
        line-height: 1.55;
        margin: 0 0 16px 0;
        font-weight: 400;
    }

    .editorial-label {
        font-size: var(--text-sm) !important;
        text-transform: none !important;
        letter-spacing: 0 !important;
        color: var(--text-muted);
        font-weight: 600;
    }

    /* Buttons */
    .stButton > button {
        border-radius: 6px !important;
        font-size: var(--text-base) !important;
        font-weight: 500 !important;
        padding: 6px 14px !important;
        transition: background-color 160ms var(--ease-out), border-color 160ms var(--ease-out), color 160ms var(--ease-out) !important;
        box-shadow: none !important;
    }

    .stButton > button[kind="primary"] {
        background-color: var(--accent-ink) !important;
        color: #FFFFFF !important;
        border: 1px solid var(--accent-ink) !important;
    }

    .stButton > button[kind="primary"]:hover {
        background-color: #2B3036 !important;
        border-color: #2B3036 !important;
    }

    .stButton > button[kind="secondary"] {
        background-color: var(--bg-surface) !important;
        color: var(--text-primary) !important;
        border: 1px solid var(--border-default) !important;
    }

    .stButton > button[kind="secondary"]:hover {
        background-color: var(--bg-subtle) !important;
        border-color: var(--border-strong) !important;
    }

    /* Sidebar: flat minimal list */
    [data-testid="stSidebar"] {
        background-color: var(--bg-sidebar);
        border-right: 1px solid var(--border-default);
    }

    [data-testid="stSidebar"] [data-testid="stSidebarContent"] {
        padding-top: 1.5rem;
    }

    [data-testid="stSidebar"] .stButton > button {
        text-align: left !important;
        justify-content: flex-start !important;
        padding: 7px 12px !important;
        font-size: var(--text-base) !important;
        border-radius: 6px !important;
        margin-bottom: 2px !important;
        width: 100% !important;
        border: 1px solid transparent !important;
        box-shadow: none !important;
    }

    [data-testid="stSidebar"] .stButton > button[kind="primary"] {
        background-color: #EAE8E3 !important;
        color: var(--text-primary) !important;
        border-color: transparent !important;
        border-left: 2.5px solid var(--accent-ink) !important;
        border-radius: 0 6px 6px 0 !important;
        font-weight: 600 !important;
    }

    [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
        background-color: #E3E0D9 !important;
    }

    [data-testid="stSidebar"] .stButton > button[kind="secondary"] {
        background-color: transparent !important;
        color: var(--text-muted) !important;
        border-color: transparent !important;
        font-weight: 500 !important;
    }

    [data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {
        background-color: #EFEDE8 !important;
        color: var(--text-primary) !important;
    }

    /* Sidebar selectbox label */
    [data-testid="stSidebar"] .stSelectbox label {
        font-size: var(--text-sm) !important;
        text-transform: none !important;
        letter-spacing: 0 !important;
        color: var(--text-muted) !important;
        font-weight: 500 !important;
    }

    .mr-sidebar-status {
        font-size: var(--text-sm);
        line-height: 1.5;
        color: var(--text-muted);
        padding: 8px 0 4px 0;
        border-top: 1px solid var(--border-default);
        margin-top: 8px;
    }

    .mr-sidebar-status b {
        color: var(--text-primary);
        font-weight: 600;
    }

    /* Keep sidebar utility buttons visibly outlined */
    [data-testid="stSidebar"] .mr-side-util + div .stButton > button,
    [data-testid="stSidebar"] .stDownloadButton > button {
        border: 1px solid var(--border-default) !important;
        background-color: var(--bg-surface) !important;
        color: var(--text-primary) !important;
        font-size: var(--text-sm) !important;
        padding: 6px 12px !important;
        justify-content: center !important;
        text-align: center !important;
    }

    [data-testid="stSidebar"] .stDownloadButton > button:hover {
        background-color: var(--bg-subtle) !important;
        border-color: var(--border-strong) !important;
    }

    /* Segmented control (Level-2 in-page navigation) */
    [data-testid="stSegmentedControl"] {
        background-color: var(--bg-subtle) !important;
        padding: 3px !important;
        border-radius: 6px !important;
        border: 1px solid var(--border-default) !important;
        margin-bottom: 18px !important;
    }

    [data-testid="stSegmentedControl"] button {
        font-size: var(--text-base) !important;
        font-weight: 500 !important;
        color: var(--text-muted) !important;
        border: none !important;
        background-color: transparent !important;
        border-radius: 4px !important;
        padding: 6px 14px !important;
        transition: background-color 150ms var(--ease-out), color 150ms var(--ease-out) !important;
    }

    [data-testid="stSegmentedControl"] button:hover {
        color: var(--text-primary) !important;
        background-color: rgba(255, 255, 255, 0.55) !important;
    }

    [data-testid="stSegmentedControl"] button[aria-checked="true"],
    [data-testid="stSegmentedControl"] button[aria-pressed="true"] {
        color: var(--text-primary) !important;
        background-color: var(--bg-surface) !important;
        font-weight: 600 !important;
        box-shadow: 0 1px 2px rgba(20, 23, 26, 0.06) !important;
    }

    /* Tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 4px;
        border-bottom: 1px solid var(--border-default);
        padding-bottom: 0;
        margin-bottom: 16px;
    }

    .stTabs [data-baseweb="tab"] {
        font-size: var(--text-base);
        font-weight: 500;
        color: var(--text-muted);
        padding: 8px 14px;
        border-radius: 0;
        background-color: transparent;
        border: none;
        border-bottom: 2px solid transparent;
    }

    .stTabs [aria-selected="true"] {
        color: var(--text-primary) !important;
        background-color: transparent !important;
        border-bottom: 2px solid var(--accent-ink) !important;
        font-weight: 600 !important;
    }

    /* Metrics: flat, airy surface instead of heavy nested borders */
    div[data-testid="stMetric"] {
        background-color: var(--bg-surface);
        border: 1px solid var(--border-default);
        border-radius: 6px;
        padding: 12px 16px;
        box-shadow: none;
    }

    div[data-testid="stMetricLabel"] {
        font-size: var(--text-sm) !important;
        text-transform: none !important;
        letter-spacing: 0 !important;
        color: var(--text-muted) !important;
        font-weight: 500 !important;
    }

    div[data-testid="stMetricValue"] {
        font-family: 'Geist', -apple-system, sans-serif !important;
        font-variant-numeric: tabular-nums !important;
        font-size: 24px !important;
        font-weight: 600 !important;
        color: var(--text-primary) !important;
        letter-spacing: -0.02em !important;
    }

    div[data-testid="stMetricDelta"] {
        font-family: 'Geist', -apple-system, sans-serif !important;
        font-variant-numeric: tabular-nums !important;
        font-size: var(--text-sm) !important;
    }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: var(--bg-surface) !important;
        border: 1px solid var(--border-default) !important;
        border-radius: 6px !important;
        box-shadow: none !important;
    }

    /* Clean alert banner */
    .mr-notice {
        background-color: var(--status-warn-bg);
        border: 1px solid #EBD7A0;
        border-radius: 6px;
        padding: 10px 14px;
        margin-bottom: 14px;
        font-size: var(--text-base);
        color: var(--status-warn);
        line-height: 1.5;
    }

    /* Surface blocks in System page */
    .mr-surface {
        background-color: var(--bg-surface);
        border: 1px solid var(--border-default);
        border-radius: 6px;
        padding: 16px 18px;
        font-size: var(--text-base);
        line-height: 1.65;
        color: var(--text-body);
    }

    hr {
        border-color: var(--border-default) !important;
        margin: 14px 0 !important;
    }

    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
            transition-duration: 0.01ms !important;
            animation-duration: 0.01ms !important;
        }
    }
</style>
""", unsafe_allow_html=True)

def _file_version(path: Path) -> Tuple[int, int]:
    try:
        s = path.stat()
        return (s.st_mtime_ns, s.st_size)
    except OSError:
        return (0, 0)


def _db_cache_key(db_path: Path) -> Tuple[str, Tuple[int, int], Tuple[int, int]]:
    wal_path = Path(f"{db_path}-wal")
    return (str(db_path), _file_version(db_path), _file_version(wal_path))


@st.cache_resource(show_spinner=False)
def _get_repository() -> MarketRadarRepository:
    """Initialize DB schema once per server process instead of twice per rerun."""
    return MarketRadarRepository()


@st.cache_data(ttl=60, show_spinner=False)
def _load_snapshots_list(cache_key, db_path_str: str, limit: int = 20):
    return MarketRadarRepository(Path(db_path_str)).get_snapshots_list(limit=limit)


@st.cache_data(ttl=60, show_spinner=False)
def _load_snapshot_by_id(cache_key, db_path_str: str, snapshot_id: int):
    return MarketRadarRepository(Path(db_path_str)).get_snapshot_by_id(snapshot_id)


@st.cache_data(ttl=60, show_spinner=False)
def _load_candidates_by_snapshot(cache_key, db_path_str: str, snapshot_id: int):
    return MarketRadarRepository(Path(db_path_str)).get_candidates_by_snapshot(snapshot_id)


@st.cache_data(ttl=60, show_spinner=False)
def _load_latest_bases(cache_key, db_path_str: str, as_of: str):
    return MarketRadarRepository(Path(db_path_str)).get_latest_base_snapshots(as_of=as_of)


@st.cache_data(ttl=60, show_spinner=False)
def _count_latest_bases(cache_key, db_path_str: str, as_of: str) -> int:
    conn = get_connection(Path(db_path_str))
    try:
        query = """
            SELECT COUNT(DISTINCT COALESCE(base_id, symbol)) AS cnt
            FROM base_snapshots
            WHERE (base_id IS NOT NULL OR symbol IS NOT NULL)
              AND state != 'none'
        """
        params = []
        if as_of:
            query += " AND as_of <= ?"
            params.append(as_of)
        row = conn.execute(query, params).fetchone()
        return int(row["cnt"]) if row else 0
    except Exception:
        return 0
    finally:
        conn.close()


@st.cache_data(ttl=60, show_spinner=False)
def _load_unread_count(cache_key, db_path_str: str, as_of: str) -> int:
    r = MarketRadarRepository(Path(db_path_str))
    cnt = r.get_unread_event_count(session_date=as_of)
    if cnt == 0 and not r.get_signal_events(session_date=as_of, limit=1):
        cnt = r.get_unread_event_count()
    return cnt


@st.cache_data(ttl=60, show_spinner=False)
def _build_candidates_csv(cache_key, db_path_str: str, snapshot_id: int) -> str:
    cands = _load_candidates_by_snapshot(cache_key, db_path_str, snapshot_id)
    if not cands:
        return ""
    export_cols = [
        "rank", "symbol", "company_name", "sector", "sub_industry",
        "group_type", "setup_type", "status", "score", "is_oneil_leader",
        "close_price", "trigger_price", "invalidation_price", "atr14", "atr_pct",
        "perf_1d", "perf_5d", "perf_20d"
    ]
    available_cols = [col for col in export_cols if col in cands[0]]
    return pd.DataFrame(cands)[available_cols].to_csv(index=False)


# Initialize database once per process and compute lightweight DB version key for caching
repo = _get_repository()
_active_db_path = Path(repo.db_path or DB_PATH).resolve()
_active_db_str = str(_active_db_path)
_db_key = _db_cache_key(_active_db_path)

# Snapshot Selection & Data Loading
snapshots_list = _load_snapshots_list(_db_key, _active_db_str, limit=20)
selected_snapshot = None
selected_snapshot_id = None
options = {}

if snapshots_list:
    options = {
        f"#{s['id']} · {s['as_of']} ({s['coverage_pct']*100:.0f}%)": s["id"]
        for s in snapshots_list
    }
    if "selected_snapshot_id" not in st.session_state or st.session_state["selected_snapshot_id"] not in [s["id"] for s in snapshots_list]:
        st.session_state["selected_snapshot_id"] = snapshots_list[0]["id"]
    selected_snapshot_id = st.session_state["selected_snapshot_id"]
    selected_snapshot = _load_snapshot_by_id(_db_key, _active_db_str, selected_snapshot_id)

# Evaluate Data Invariants & Freshness
is_invariant_violation = False
is_legacy = False
is_stale = False
session_age = None
as_of = ""
valid_u = 0
total_u = 0
cov = 0.0
cov_252 = 0.0
status_label = ""
status_color = "#5C6066"
status_bg = "#F4F3F0"
status_note = ""

if selected_snapshot:
    as_of = selected_snapshot.get("as_of", "N/A")
    cov = selected_snapshot.get("coverage_pct", 0.0) * 100.0
    cov_252 = selected_snapshot.get("coverage_252d", 0.0) * 100.0
    snap_status = selected_snapshot.get("status", "complete")
    valid_u = selected_snapshot.get("valid_universe", 0)
    total_u = selected_snapshot.get("total_universe", 0)

    is_invariant_violation = (total_u > 0 and valid_u > total_u)
    session_age = compute_session_age(as_of)
    is_stale = bool(session_age and (session_age.get("is_stale") or session_age.get("lag_sessions", 0) > 0 or not session_age.get("is_latest", True)))
    is_legacy = (snap_status in ("legacy", "legacy_incompatible") or is_invariant_violation or cov_252 < 0.5)

    if is_invariant_violation:
        status_label, status_color, status_bg = "Lỗi bất biến", "#9A2B2B", "#FCEEEF"
        status_note = "Số mã hợp lệ vượt tổng vũ trụ."
    elif is_legacy:
        status_label, status_color, status_bg = "Legacy", "#7A5400", "#FBF4E1"
        status_note = "Snapshot cũ trước nâng cấp schema."
    elif is_stale:
        lag = session_age.get("lag_sessions", 1)
        status_label = f"Chậm {lag} phiên"
        status_color = "#9A2B2B" if lag > 1 else "#7A5400"
        status_bg = "#FCEEEF" if lag > 1 else "#FBF4E1"
        status_note = f"Dữ liệu lịch sử, chậm {lag} phiên."
    elif snap_status == "complete":
        status_label, status_color, status_bg = "Đạt chuẩn", "#265936", "#EDF4EF"
        status_note = "Đồng phiên và đạt chuẩn."
    else:
        status_label, status_color, status_bg = "Degraded", "#9A2B2B", "#FCEEEF"
        status_note = "Độ bao phủ chưa đạt ngưỡng."

status_badge_html = (
    f'<span class="mr-status-inline" style="background: {status_bg}; color: {status_color};">'
    f'{status_label}</span>'
    if status_label else ""
)

# Navigation State Handling (backward-compatible with legacy leaf IDs)
resolve_initial_page(st.session_state)

# Snapshot Data Extraction
active_page = st.session_state["active_page"]
candidates = []
base_records = []
base_count = 0
unread_cnt = 0

if selected_snapshot:
    current_snapshot_id = selected_snapshot["id"]
    if st.session_state.get("wf_snapshot_id") != current_snapshot_id:
        previous_nav = st.session_state.get("cand_nav_from")
        if isinstance(previous_nav, dict) and previous_nav.get("page") == "Luồng rà soát":
            for key in ("cand_nav_from", "cand_sector_filter", "cand_sub_industry_filter"):
                st.session_state.pop(key, None)
        from app.components.review_workflow import sync_review_context
        sync_review_context(st.session_state, current_snapshot_id)
    candidates = _load_candidates_by_snapshot(_db_key, _active_db_str, current_snapshot_id)
    if active_page == "Nền giá & bứt phá":
        base_records = _load_latest_bases(_db_key, _active_db_str, as_of)
        base_count = len(base_records)
    else:
        base_count = _count_latest_bases(_db_key, _active_db_str, as_of)
    unread_cnt = _load_unread_count(_db_key, _active_db_str, as_of)

nav_groups = build_nav_groups(unread_cnt, len(candidates), base_count)
active_group = get_group_for_page(active_page, unread_cnt, len(candidates), base_count)
# Remember last viewed leaf tab inside each group
st.session_state[f"last_tab_{active_group['id']}"] = active_page

# Sidebar: Wordmark + 6 flat navigation items
st.sidebar.markdown('<div class="mr-brand">Market Radar</div>', unsafe_allow_html=True)
st.sidebar.markdown(f'<div class="mr-brand-meta">S&P 500 &middot; {RULE_VERSION}</div>', unsafe_allow_html=True)

for group in nav_groups:
    is_active_group = (group["id"] == active_group["id"])
    btn_type = "primary" if is_active_group else "secondary"
    if st.sidebar.button(group["label"], key=f"nav_group_{group['id']}", use_container_width=True, type=btn_type):
        if not is_active_group:
            # Restore the last-used tab in that group if valid, else its default
            valid_pids = [pid for pid, _ in group["items"]]
            target = st.session_state.get(f"last_tab_{group['id']}", group["default_page"])
            if target not in valid_pids:
                target = group["default_page"]
            st.session_state["active_page"] = target
            st.rerun()

st.sidebar.markdown('<div style="height: 12px;"></div>', unsafe_allow_html=True)
st.sidebar.divider()

# Sidebar: Snapshot selector + compact 2-line status
if snapshots_list:
    snapshot_labels = list(options.keys())
    current_label_idx = next((idx for idx, (_, sid) in enumerate(options.items()) if sid == selected_snapshot_id), 0)
    chosen_label = st.sidebar.selectbox("Snapshot", snapshot_labels, index=current_label_idx)
    new_snapshot_id = options[chosen_label]
    if new_snapshot_id != selected_snapshot_id:
        st.session_state["selected_snapshot_id"] = new_snapshot_id
        st.rerun()

    st.sidebar.markdown(f"""
    <div class="mr-sidebar-status">
        <div><b>{as_of}</b> &middot; {status_badge_html}</div>
        <div>Phủ {valid_u}/{total_u} ({cov:.0f}%) &middot; 1Y {cov_252:.0f}%</div>
    </div>
    """, unsafe_allow_html=True)
else:
    st.sidebar.info("Chưa có snapshot trong cơ sở dữ liệu.")

# Sidebar: Compact secondary actions (Update + Export CSV)
st.sidebar.markdown('<div class="mr-side-util"></div>', unsafe_allow_html=True)
if st.sidebar.button("Cập nhật dữ liệu", key="sidebar_run_update_btn", use_container_width=True, type="secondary"):
    with st.spinner("Đang tải dữ liệu S&P 500, ETF và tính toán chỉ số..."):
        from jobs.update_pipeline import run_update_pipeline
        res = run_update_pipeline()
        if res.get("success"):
            st.cache_data.clear()
            st.sidebar.success(f"Hoàn thành. Snapshot #{res.get('snapshot_id')}")
            st.session_state["selected_snapshot_id"] = res.get("snapshot_id")
            st.rerun()
        else:
            st.sidebar.error(res.get("message", "Lỗi cập nhật"))

if candidates:
    csv_data = _build_candidates_csv(_db_key, _active_db_str, current_snapshot_id)
    st.sidebar.download_button(
        label="Xuất ứng viên (CSV)",
        data=csv_data,
        file_name=f"market_radar_candidates_{as_of}.csv",
        mime="text/csv",
        use_container_width=True
    )

if not selected_snapshot:
    st.warning("Cơ sở dữ liệu hiện chưa có dữ liệu. Bấm 'Cập nhật dữ liệu' ở thanh bên để khởi chạy lần đầu.")
    st.stop()

# Market Status and Clock
mkt_status = get_market_status_now()

# Unified Single-Line Top Header (uses the Level-1 group name, zero duplicate hero)
header_title = active_group["id"]
st.markdown(f"""
<div class="mr-page-header">
    <h1 class="mr-page-title">{header_title}</h1>
    <div class="mr-header-meta">
        <span>Phiên {as_of}</span>
        {status_badge_html}
        <span>ET {mkt_status['et_str']} &middot; ICT {mkt_status['ict_str']}</span>
        <span style="color: {mkt_status['status_badge_color']}; font-weight: 500;">{mkt_status['status_badge']}</span>
    </div>
</div>
""", unsafe_allow_html=True)

# Compatibility & Stale Warning Banners (only shown when actually triggered)
if is_invariant_violation or is_legacy:
    reason = f"Số mã hợp lệ {valid_u}/{total_u} vi phạm bất biến vũ trụ" if is_invariant_violation else "Thiếu metadata chuẩn hóa hoặc chưa đủ độ bao phủ 1Y"
    st.markdown(f"""
    <div class="mr-notice">
        <b>Cảnh báo snapshot cũ / không tương thích:</b> Phiên {as_of} ({reason}). Bấm <b>Cập nhật dữ liệu</b> ở thanh bên để tạo snapshot mới.
    </div>
    """, unsafe_allow_html=True)
elif is_stale and session_age:
    lag = session_age.get("lag_sessions", 1)
    target_s = session_age.get("target_session", "")
    st.markdown(f"""
    <div class="mr-notice">
        <b>Dữ liệu lịch sử (chậm {lag} phiên):</b> Đang xem phiên {as_of}; phiên gần nhất là {target_s}.
    </div>
    """, unsafe_allow_html=True)

# Return-to-workflow link when hopping out of the 6-step review
if active_page != "Luồng rà soát" and st.session_state.get("wf_active"):
    back_context = " / ".join(filter(None, [st.session_state.get("wf_sector"), st.session_state.get("wf_industry")]))
    back_symbol = st.session_state.get("wf_candidate")
    back_label = " · ".join(filter(None, [back_context, back_symbol[0] if back_symbol else None]))
    back_col, back_btn = st.columns([4, 1.4])
    back_col.caption(f"Luồng rà soát snapshot #{current_snapshot_id}" + (f" · {back_label}" if back_label else ""))
    if back_btn.button("← Trở lại luồng rà soát", key="return_review_workflow", use_container_width=True):
        st.session_state["active_page"] = "Luồng rà soát"
        st.rerun()

# Level-2 In-Page Navigation (only for groups with multiple views)
def _on_subnav_change(group_id: str, seg_key: str, fallback_page: str) -> None:
    chosen = st.session_state.get(seg_key)
    if not chosen:
        # Prevent unselecting the active tab in single-select segmented controls
        st.session_state[seg_key] = fallback_page
        return
    st.session_state["active_page"] = chosen
    st.session_state[f"last_tab_{group_id}"] = chosen


group_items = active_group["items"]
if len(group_items) > 1:
    sub_ids = [pid for pid, _ in group_items]
    sub_labels = dict(group_items)
    seg_key = f"subnav_{active_group['id']}"
    # Sync widget state only when active_page changed externally (after on_change already ran)
    if st.session_state.get(seg_key) != active_page:
        st.session_state[seg_key] = active_page
    if hasattr(st, "segmented_control"):
        chosen_sub = st.segmented_control(
            active_group["id"],
            options=sub_ids,
            format_func=lambda pid: sub_labels[pid],
            key=seg_key,
            label_visibility="collapsed",
            on_change=_on_subnav_change,
            args=(active_group["id"], seg_key, active_page),
        )
    else:
        chosen_sub = st.radio(
            active_group["id"],
            options=sub_ids,
            format_func=lambda pid: sub_labels[pid],
            horizontal=True,
            key=seg_key,
            label_visibility="collapsed",
            on_change=_on_subnav_change,
            args=(active_group["id"], seg_key, active_page),
        )
    if chosen_sub and chosen_sub != active_page:
        st.session_state["active_page"] = chosen_sub
        st.session_state[f"last_tab_{active_group['id']}"] = chosen_sub
        st.rerun()

# Snapshot Data Extraction
market_metrics = selected_snapshot.get("market_metrics", {})
sector_metrics = selected_snapshot.get("sector_metrics", [])
industry_metrics = selected_snapshot.get("industry_metrics", [])
market_history = selected_snapshot.get("market_history")
sector_rotation = selected_snapshot.get("sector_rotation")
sector_health = selected_snapshot.get("sector_health")


def render_diff_section(selected_snapshot, snapshots_list, repo):
    current_snapshot_id = selected_snapshot["id"]
    curr_idx = next((i for i, s in enumerate(snapshots_list) if s["id"] == current_snapshot_id), -1)
    if curr_idx != -1 and curr_idx + 1 < len(snapshots_list):
        prev_snap_id = snapshots_list[curr_idx + 1]["id"]
        prev_snap = repo.get_snapshot_by_id(prev_snap_id)
        diff = repo.get_snapshot_diff(current_snapshot_id, prev_snap_id)

        st.markdown(
            f"<div class='editorial-sub'>Đối chiếu giữa snapshot #{current_snapshot_id} ({selected_snapshot['as_of']}) và #{prev_snap_id} ({prev_snap['as_of']}).</div>",
            unsafe_allow_html=True,
        )

        c1, c2, c3 = st.columns(3)
        c1.metric("Mã mới lọt danh sách", len(diff["added"]))
        c2.metric("Mã rời danh sách", len(diff["removed"]))
        c3.metric("Mã duy trì", len(diff["retained"]))

        if diff["added"]:
            st.markdown('<div class="editorial-label" style="margin: 16px 0 8px 0; color: #265936;">Cổ phiếu mới xuất hiện</div>', unsafe_allow_html=True)
            add_df = pd.DataFrame([{"Mã": a["symbol"], "Công ty": a["company_name"], "Nhóm": a["group_type"], "Giá": f"${a['close_price']:.2f}"} for a in diff["added"]])
            st.dataframe(add_df, use_container_width=True, hide_index=True)

        if diff["removed"]:
            st.markdown('<div class="editorial-label" style="margin: 16px 0 8px 0; color: #9A2B2B;">Cổ phiếu rời danh sách</div>', unsafe_allow_html=True)
            rem_df = pd.DataFrame([{"Mã": r["symbol"], "Công ty": r["company_name"], "Nhóm cũ": r["group_type"]} for r in diff["removed"]])
            st.dataframe(rem_df, use_container_width=True, hide_index=True)

        if diff["sector_moves"]:
            st.markdown('<div class="editorial-label" style="margin: 16px 0 8px 0;">Biến động thứ hạng ngành</div>', unsafe_allow_html=True)
            sec_df = pd.DataFrame([
                {
                    "Ngành": m["sector"],
                    "Hạng cũ": m["old_rank"],
                    "Hạng mới": m["new_rank"],
                    "Thay đổi": f"{m['change']:+d}" if m['change'] != 0 else "0"
                }
                for m in diff["sector_moves"]
            ])
            st.dataframe(sec_df, use_container_width=True, hide_index=True)
    else:
        st.info("Đây là snapshot duy nhất hoặc cũ nhất hiện có. Cần ít nhất 2 snapshot để so sánh biến động.")


def render_audit_section(selected_snapshot, repo=None):
    st.markdown('<div class="editorial-sub">Kiểm tra độ bao phủ dữ liệu, đồng hồ thị trường và chạy cập nhật thủ công.</div>', unsafe_allow_html=True)

    op_c1, op_c2 = st.columns([1.4, 3])
    with op_c1:
        if st.button("Chạy pipeline cập nhật", key="audit_page_update_btn", type="primary", use_container_width=True):
            with st.spinner("Đang thực thi update pipeline..."):
                from jobs.update_pipeline import run_update_pipeline
                res = run_update_pipeline()
                if res.get("success"):
                    st.cache_data.clear()
                    st.success(f"Cập nhật thành công. Snapshot #{res.get('snapshot_id')}.")
                    st.session_state["selected_snapshot_id"] = res.get("snapshot_id")
                    st.rerun()
                else:
                    st.error(res.get("message", "Lỗi cập nhật"))
    with op_c2:
        st.caption("Tải danh sách S&P 500 từ Wikipedia, giá EOD từ Yahoo Finance, kiểm tra độ bao phủ và tạo snapshot mới.")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # Operational summary metrics
    cov_252_local = selected_snapshot.get('coverage_252d', 0.0) * 100.0
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Mã hợp lệ", f"{selected_snapshot.get('valid_universe')}/{selected_snapshot.get('total_universe')}")
    m2.metric("Phủ đồng phiên", f"{selected_snapshot.get('coverage_pct', 0)*100:.1f}%")
    m3.metric("Lịch sử 1Y", f"{cov_252_local:.1f}%")
    m4.metric("Mã thiếu", len(selected_snapshot.get("missing_symbols", [])))

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    q1, q2 = st.columns(2)
    with q1:
        freshness_label = session_age['freshness_label'] if session_age else "N/A"
        st.markdown(f"""
        <div class="mr-surface">
            <div class="editorial-label" style="margin-bottom: 8px;">Thông số phiên & snapshot</div>
            <div><b>Phiên giao dịch:</b> {selected_snapshot.get('as_of')}</div>
            <div><b>Phiên bản quy tắc:</b> {selected_snapshot.get('rule_version')}</div>
            <div><b>Thời điểm phân tích:</b> {selected_snapshot.get('created_at')}</div>
            <div><b>Độ tươi dữ liệu:</b> {freshness_label}</div>
            <div><b>Trạng thái NYSE:</b> {mkt_status['status_badge']} ({mkt_status['status_detail']})</div>
            <div><b>Mục tiêu phiên:</b> {mkt_status['target_session']}</div>
        </div>
        """, unsafe_allow_html=True)

    with q2:
        missing = selected_snapshot.get("missing_symbols", [])
        st.markdown(f"""
        <div class="mr-surface">
            <div class="editorial-label" style="margin-bottom: 8px;">Kiểm toán mã thiếu / ngoại lệ</div>
            <div>Phạm vi: S&P 500 (Large Cap). Nguồn: Wikipedia + Yahoo Finance (giá EOD điều chỉnh).</div>
            <div style="margin-top: 6px;">Số mã thiếu: <b>{len(missing)}</b></div>
        </div>
        """, unsafe_allow_html=True)
        if missing:
            st.code(", ".join(missing))
        else:
            st.caption("Tất cả mã trong universe đều đủ dữ liệu.")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
    with st.expander("Nguyên tắc vận hành dữ liệu", expanded=False):
        st.markdown(
            "1. **Chi phí 0 đồng:** Sử dụng Wikipedia và Yahoo Finance công khai.\n"
            "2. **Xử lý ngoại lệ:** Mã thiếu dữ liệu bị loại trừ khỏi điểm số (không gán 0 giả).\n"
            "3. **Ngân hàng & tài chính:** Cơ cấu đòn bẩy và dòng tiền được gắn nhãn riêng.\n"
            "4. **Short:** Luôn kiểm tra khả năng vay và phí vay thực tế tại broker."
        )


# Main Page Router (imports & renders ONLY the active leaf view)
if active_page == "Tổng hợp phiên":
    from app.components.today_dashboard import render_today_dashboard
    render_today_dashboard(
        as_of=as_of,
        candidates=candidates,
        repo=repo
    )
elif active_page == "Luồng rà soát":
    from app.components.review_workflow import render_review_workflow
    render_review_workflow(selected_snapshot, candidates, repo)
elif active_page == "Lịch BCTC":
    from app.components.earnings_calendar import render_earnings_calendar_section
    render_earnings_calendar_section(
        as_of=as_of,
        candidates=candidates,
        repo=repo
    )
elif active_page == "Ứng viên":
    from app.components.candidate_cards import render_candidates_section
    render_candidates_section(
        candidates,
        as_of=as_of,
        repo=repo,
        snapshot_id=current_snapshot_id
    )
elif active_page == "Nền giá & bứt phá":
    from app.components.base_watchlist import render_base_watchlist
    render_base_watchlist(
        base_records=base_records,
        as_of=as_of,
        repo=repo,
        snapshot_id=current_snapshot_id,
        candidates=candidates
    )
elif active_page == "Thị trường":
    from app.components.metrics_cards import render_market_overview
    start_col, start_button = st.columns([4.2, 1.4])
    start_col.caption("Bước 1/6: Đọc bối cảnh thị trường trước khi lọc ngành và chọn ứng viên.")
    if start_button.button("Bắt đầu rà soát 6 bước →", key="market_start_review", use_container_width=True):
        st.session_state["active_page"] = "Luồng rà soát"
        st.rerun()
    render_market_overview(
        market_metrics,
        as_of=as_of,
        coverage_pct=selected_snapshot.get("coverage_pct", 0.0),
        total_universe=total_u,
        valid_universe=valid_u,
        market_history=market_history,
        snapshot_id=current_snapshot_id,
        repo=repo
    )
elif active_page == "Ngành":
    from app.components.sector_table import render_sector_section
    render_sector_section(
        sector_metrics,
        industry_metrics,
        view_mode="macro",
        sector_rotation=sector_rotation,
        sector_health=sector_health,
        as_of=as_of,
        repo=repo
    )
elif active_page == "Nhóm ngành":
    from app.components.sector_table import render_sector_section
    render_sector_section(
        sector_metrics,
        industry_metrics,
        view_mode="heatmap",
        as_of=as_of,
        repo=repo
    )
elif active_page == "Chất lượng tín hiệu":
    from app.components.signal_performance import render_signal_performance_section
    render_signal_performance_section(
        repo,
        rule_version=selected_snapshot.get("rule_version")
    )
elif active_page == "Thay đổi giữa phiên":
    render_diff_section(selected_snapshot, snapshots_list, repo)
elif active_page == "Dòng tiền OFI":
    from app.components.ofi_flow import render_ofi_section
    render_ofi_section(candidates, as_of)
elif active_page == "Dữ liệu & vận hành":
    render_audit_section(selected_snapshot, repo)
