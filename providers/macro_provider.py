"""
US Macro & Market Cross-Asset Provider for SPX Context.

Sources:
- FRED JSON API (when FRED_API_KEY is configured) + FRED Release Calendar
  (`release/dates` with `include_release_dates_with_no_data=true`)
- Automatic fallback to FRED public CSV endpoint (`fredgraph.csv`) when
  FRED_API_KEY is empty or unavailable
- Yahoo Finance (`yfinance`) for timely daily market indicators (^TNX, ^VIX, DX-Y.NYB)
"""
from __future__ import annotations

import csv
import io
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
import yfinance as yf

from config.settings import FRED_API_BASE_URL, FRED_API_KEY

logger = logging.getLogger("macro_provider")

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

MACRO_GROUPS: List[Tuple[str, str]] = [
    ("rates", "🏦 Lãi suất & Trái phiếu"),
    ("inflation", "🔥 Lạm phát"),
    ("labor", "👷 Thị trường lao động"),
    ("growth", "📈 Tăng trưởng & Tiêu dùng"),
    ("market", "⚡ Thị trường & Tâm lý"),
]

# Core SPX-relevant US economic & cross-asset indicators.
# Note: ISM PMI and CB Consumer Confidence are proprietary and excluded from FRED;
# we track official FRED equivalents (UMCSENT, GDP, Retail Sales, Labor & Inflation).
MACRO_INDICATOR_SPECS: List[Dict[str, Any]] = [
    # 1. Rates & Bonds
    {
        "key": "fed_funds",
        "label": "Fed Funds Rate",
        "group": "rates",
        "source_type": "fred",
        "fred_series_id": "DFF",
        "fred_release_id": 18,
        "fred_release_name": "H.15 Lãi suất Fed",
        "transform": "level",
        "unit": "%",
        "delta_unit": "bps",
        "delta_scale": 100.0,
        "description": "Lãi suất điều hành liên ngân hàng hiệu dụng của Cục Dự trữ Liên bang Mỹ (Fed).",
        "spx_impact": "Quyết định trực tiếp chi phí vốn và mức định giá P/E của SPX; lãi suất hạ nhiệt thường hỗ trợ nhóm cổ phiếu tăng trưởng.",
        "schedule_label": "Cập nhật hàng ngày (H.15); biên độ mục tiêu thay đổi theo kỳ họp FOMC (8 lần/năm, 14:00 ET / 01:00–02:00 giờ VN).",
    },
    {
        "key": "us10y",
        "label": "US 10Y Yield",
        "group": "rates",
        "source_type": "yfinance",
        "yfinance_ticker": "^TNX",
        "fred_series_id": "DGS10",
        "fred_release_id": 18,
        "fred_release_name": "H.15 Lợi suất TPCP Mỹ",
        "transform": "level",
        "unit": "%",
        "delta_unit": "bps",
        "delta_scale": 100.0,
        "description": "Lợi suất trái phiếu Chính phủ Mỹ kỳ hạn 10 năm — lãi suất phi rủi ro chuẩn toàn cầu.",
        "spx_impact": "US10Y tăng vọt làm tăng lãi suất chiết khấu dòng tiền tương lai và gây áp lực giảm lên định giá SPX (đặc biệt nhóm Tech).",
        "schedule_label": "Giao dịch liên tục các ngày làm việc (T2–T6 theo giờ thị trường trái phiếu Mỹ).",
    },
    {
        "key": "us02y",
        "label": "US 2Y Yield",
        "group": "rates",
        "source_type": "fred",
        "fred_series_id": "DGS2",
        "fred_release_id": 18,
        "fred_release_name": "H.15 Lợi suất TPCP Mỹ",
        "transform": "level",
        "unit": "%",
        "delta_unit": "bps",
        "delta_scale": 100.0,
        "description": "Lợi suất trái phiếu Chính phủ Mỹ kỳ hạn 2 năm — nhạy cảm nhất với kỳ vọng chính sách của Fed.",
        "spx_impact": "Phản ánh sớm kỳ vọng tăng/cắt lãi suất của thị trường trước cả quyết định FOMC.",
        "schedule_label": "Hàng ngày làm việc (FRED H.15, thường cập nhật cuối ngày ET / sáng sớm giờ VN).",
    },
    {
        "key": "yield_curve_10y2y",
        "label": "10Y − 2Y Spread",
        "group": "rates",
        "source_type": "fred",
        "fred_series_id": "T10Y2Y",
        "fred_release_id": 18,
        "fred_release_name": "H.15 Đường cong lợi suất",
        "transform": "level",
        "unit": "%",
        "delta_unit": "bps",
        "delta_scale": 100.0,
        "description": "Chênh lệch lợi suất trái phiếu Mỹ 10 năm trừ 2 năm (độ dốc đường cong lợi suất).",
        "spx_impact": "Đảo ngược (< 0%) là tín hiệu cảnh báo suy thoái lịch sử; dốc trở lại (un-inversion) thường đi kèm giai đoạn chuyển pha vĩ mô quan trọng.",
        "schedule_label": "Hàng ngày làm việc (FRED cập nhật sau khi đóng cửa thị trường trái phiếu Mỹ).",
    },
    {
        "key": "hy_spread",
        "label": "HY Credit Spread",
        "group": "rates",
        "source_type": "fred",
        "fred_series_id": "BAMLH0A0HYM2",
        "fred_release_id": None,
        "fred_release_name": "ICE BofA High Yield OAS",
        "transform": "level",
        "unit": "%",
        "delta_unit": "bps",
        "delta_scale": 100.0,
        "description": "Chênh lệch lợi suất trái phiếu doanh nghiệp rủi ro cao (High Yield OAS) so với TPCP Mỹ.",
        "spx_impact": "Thước đo sớm căng thẳng tín dụng; HY Spread bung rộng mạnh thường đi trước hoặc khuếch đại nhịp giảm của SPX.",
        "schedule_label": "Hàng ngày làm việc (FRED cập nhật độ trễ T+1 ngày làm việc).",
    },
    # 2. Inflation
    {
        "key": "cpi_yoy",
        "label": "CPI (YoY)",
        "group": "inflation",
        "source_type": "fred",
        "fred_series_id": "CPIAUCSL",
        "fred_release_id": 10,
        "fred_release_name": "CPI (Lạm phát tiêu dùng)",
        "transform": "yoy",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Chỉ số giá tiêu dùng toàn phần (so với cùng kỳ năm trước), đo lạm phát rổ hàng hóa & dịch vụ hộ gia đình.",
        "spx_impact": "Gây biến động mạnh ngay lúc công bố; CPI cao hơn dự báo khiến thị trường định giá lại lộ trình lãi suất của Fed và tạo áp lực bán SPX.",
        "schedule_label": "Hàng tháng · thường công bố vào giữa tháng (ngày 10–15) lúc 08:30 ET (19:30/20:30 giờ VN).",
    },
    {
        "key": "core_cpi_yoy",
        "label": "Core CPI (YoY)",
        "group": "inflation",
        "source_type": "fred",
        "fred_series_id": "CPILFESL",
        "fred_release_id": 10,
        "fred_release_name": "CPI (Lạm phát tiêu dùng)",
        "transform": "yoy",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Lạm phát tiêu dùng lõi (loại trừ thực phẩm và năng lượng), phản ánh xu hướng lạm phát bền vững.",
        "spx_impact": "Được giới đầu tư theo dõi sát hơn CPI toàn phần vì ít nhiễu giá dầu; Core CPI hạ nhiệt là chất xúc tác tích cực cho SPX.",
        "schedule_label": "Hàng tháng · công bố cùng lúc với CPI (08:30 ET / 19:30–20:30 giờ VN).",
    },
    {
        "key": "core_pce_yoy",
        "label": "Core PCE (YoY)",
        "group": "inflation",
        "source_type": "fred",
        "fred_series_id": "PCEPILFE",
        "fred_release_id": 54,
        "fred_release_name": "PCE (Thu nhập & Chi tiêu)",
        "transform": "yoy",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Chỉ số giá chi tiêu tiêu dùng cá nhân lõi — thước đo lạm phát ưa thích nhất của Fed (mục tiêu 2%).",
        "spx_impact": "Trực tiếp định hình quyết định lãi suất của Fed; tiến gần về 2% giúp mở dư địa nới lỏng tiền tệ cho SPX.",
        "schedule_label": "Hàng tháng · thường công bố thứ Sáu cuối tháng lúc 08:30 ET (19:30/20:30 giờ VN).",
    },
    {
        "key": "ppi_yoy",
        "label": "PPI Final Demand (YoY)",
        "group": "inflation",
        "source_type": "fred",
        "fred_series_id": "PPIFIS",
        "fred_release_id": 46,
        "fred_release_name": "PPI (Giá sản xuất)",
        "transform": "yoy",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Chỉ số giá sản xuất đầu ra cuối cùng, đo áp lực lạm phát từ phía chi phí doanh nghiệp.",
        "spx_impact": "Chỉ báo sớm cho PCE và biên lợi nhuận doanh nghiệp trong S&P 500.",
        "schedule_label": "Hàng tháng · thường công bố sau CPI 1 ngày lúc 08:30 ET (19:30/20:30 giờ VN).",
    },
    # 3. Labor Market
    {
        "key": "nfp_change",
        "label": "Non-Farm Payrolls",
        "group": "labor",
        "source_type": "fred",
        "fred_series_id": "PAYEMS",
        "fred_release_id": 50,
        "fred_release_name": "NFP (Bảng lương phi NN)",
        "transform": "mom_diff",
        "unit": "K",
        "delta_unit": "K",
        "delta_scale": 1.0,
        "description": "Số việc làm mới tạo ra trong khu vực phi nông nghiệp Mỹ mỗi tháng (đơn vị: nghìn việc làm).",
        "spx_impact": "Quá thấp gây lo ngại suy thoái; quá nóng khi lạm phát cao có thể khiến Fed trì hoãn cắt lãi suất. Mức vừa phải (Goldilocks) tốt nhất cho SPX.",
        "schedule_label": "Hàng tháng · thứ Sáu đầu tiên của tháng lúc 08:30 ET (19:30/20:30 giờ VN).",
    },
    {
        "key": "unemployment_rate",
        "label": "Unemployment Rate",
        "group": "labor",
        "source_type": "fred",
        "fred_series_id": "UNRATE",
        "fred_release_id": 50,
        "fred_release_name": "NFP (Bảng lương phi NN)",
        "transform": "level",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Tỷ lệ thất nghiệp toàn phần của lực lượng lao động Mỹ.",
        "spx_impact": "Tăng nhanh đột ngột (kích hoạt Quy tắc Sahm) thường làm dấy lên lo ngại suy thoái và kéo SPX điều chỉnh mạnh.",
        "schedule_label": "Hàng tháng · công bố cùng NFP vào thứ Sáu đầu tiên của tháng (08:30 ET).",
    },
    {
        "key": "avg_hourly_earnings",
        "label": "Avg Hourly Earnings (YoY)",
        "group": "labor",
        "source_type": "fred",
        "fred_series_id": "CES0500000003",
        "fred_release_id": 50,
        "fred_release_name": "NFP (Bảng lương phi NN)",
        "transform": "yoy",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Tốc độ tăng thu nhập bình quân theo giờ khu vực tư nhân (YoY).",
        "spx_impact": "Tiền lương tăng quá nóng duy trì áp lực lạm phát dịch vụ (sticky inflation) và thu hẹp biên lợi nhuận doanh nghiệp.",
        "schedule_label": "Hàng tháng · công bố cùng NFP vào thứ Sáu đầu tiên của tháng (08:30 ET).",
    },
    {
        "key": "jobless_claims",
        "label": "Initial Jobless Claims",
        "group": "labor",
        "source_type": "fred",
        "fred_series_id": "ICSA",
        "fred_release_id": 180,
        "fred_release_name": "Trợ cấp thất nghiệp tuần",
        "transform": "level_k",
        "unit": "K",
        "delta_unit": "K",
        "delta_scale": 1.0,
        "description": "Số đơn xin trợ cấp thất nghiệp lần đầu trong tuần (đơn vị: nghìn đơn).",
        "spx_impact": "Chỉ báo tần suất cao nhạy nhất với sự suy yếu của thị trường lao động; vượt bền vững trên 250K–300K là cảnh báo rủi ro tăng trưởng.",
        "schedule_label": "Hàng tuần · thứ Năm hàng tuần lúc 08:30 ET (19:30/20:30 giờ VN).",
    },
    {
        "key": "jolts",
        "label": "JOLTS Job Openings",
        "group": "labor",
        "source_type": "fred",
        "fred_series_id": "JTSJOL",
        "fred_release_id": 192,
        "fred_release_name": "JOLTS (Cơ hội việc làm)",
        "transform": "level_m",
        "unit": "M",
        "delta_unit": "M",
        "delta_scale": 1.0,
        "description": "Tổng số vị trí việc làm đang mở tuyển trên toàn nước Mỹ (đơn vị: triệu vị trí).",
        "spx_impact": "Đo độ nóng của nhu cầu tuyển dụng; giảm có trật tự giúp hạ nhiệt lạm phát lương mà không làm tăng thất nghiệp.",
        "schedule_label": "Hàng tháng · thường công bố thứ Ba đầu tiên của tháng lúc 10:00 ET (21:00/22:00 giờ VN, trễ 1 tháng).",
    },
    # 4. Growth & Consumer
    {
        "key": "gdp_qoq",
        "label": "Real GDP (QoQ Ann.)",
        "group": "growth",
        "source_type": "fred",
        "fred_series_id": "A191RL1Q225SBEA",
        "fred_release_id": 53,
        "fred_release_name": "GDP Mỹ",
        "transform": "level",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Tốc độ tăng trưởng GDP thực tế theo quý đã quy năm (SAAR).",
        "spx_impact": "Xác nhận nền tảng tăng trưởng doanh thu & lợi nhuận EPS của doanh nghiệp Mỹ; 2 quý âm liên tiếp là tín hiệu suy thoái kỹ thuật.",
        "schedule_label": "Hàng quý · công bố 3 bản (Advance, Second, Third) vào cuối tháng lúc 08:30 ET.",
    },
    {
        "key": "retail_sales_mom",
        "label": "Retail Sales (MoM)",
        "group": "growth",
        "source_type": "fred",
        "fred_series_id": "RSAFS",
        "fred_release_id": 9,
        "fred_release_name": "Doanh số bán lẻ",
        "transform": "mom",
        "unit": "%",
        "delta_unit": "% pts",
        "delta_scale": 1.0,
        "description": "Tăng trưởng doanh số bán lẻ và dịch vụ ăn uống theo tháng (MoM).",
        "spx_impact": "Tiêu dùng chiếm ~70% GDP Mỹ; doanh số bán lẻ khỏe giúp giữ vững kỳ vọng doanh thu của các doanh nghiệp S&P 500.",
        "schedule_label": "Hàng tháng · thường công bố khoảng ngày 14–18 lúc 08:30 ET (19:30/20:30 giờ VN).",
    },
    {
        "key": "umich_sentiment",
        "label": "UMich Sentiment",
        "group": "growth",
        "source_type": "fred",
        "fred_series_id": "UMCSENT",
        "fred_release_id": 91,
        "fred_release_name": "Niềm tin tiêu dùng UMich",
        "transform": "level",
        "unit": "pts",
        "delta_unit": "pts",
        "delta_scale": 1.0,
        "description": "Chỉ số niềm tin người tiêu dùng Đại học Michigan (thay thế miễn phí cho CB Consumer Confidence).",
        "spx_impact": "Đo tâm lý chi tiêu hộ gia đình; sụt giảm sâu kéo dài thường báo hiệu tiêu dùng chậm lại.",
        "schedule_label": "Hàng tháng · bản sơ bộ giữa tháng & bản chính thức cuối tháng lúc 10:00 ET (21:00/22:00 giờ VN).",
    },
    # 5. Market & Sentiment
    {
        "key": "vix",
        "label": "CBOE VIX",
        "group": "market",
        "source_type": "yfinance",
        "yfinance_ticker": "^VIX",
        "fred_series_id": "VIXCLS",
        "fred_release_id": None,
        "fred_release_name": "CBOE Volatility Index",
        "transform": "level",
        "unit": "pts",
        "delta_unit": "pts",
        "delta_scale": 1.0,
        "description": "Chỉ số đo biến động kỳ vọng 30 ngày của S&P 500 (thước đo nỗi sợ hãi của thị trường).",
        "spx_impact": "Tương quan nghịch mạnh với SPX: VIX < 15 là trạng thái bình ổn; > 20 là thận trọng; > 30 là hoảng loạn/phòng hộ mạnh.",
        "schedule_label": "Cập nhật liên tục trong phiên giao dịch Mỹ (09:30–16:00 ET).",
    },
    {
        "key": "dxy",
        "label": "US Dollar Index (DXY)",
        "group": "market",
        "source_type": "yfinance",
        "yfinance_ticker": "DX-Y.NYB",
        "fred_series_id": "DTWEXBGS",
        "fred_release_id": None,
        "fred_release_name": "US Dollar Index",
        "transform": "level",
        "unit": "pts",
        "delta_unit": "pts",
        "delta_scale": 1.0,
        "description": "Chỉ số sức mạnh đồng USD so với rổ 6 đồng tiền chủ chốt (EUR, JPY, GBP, CAD, SEK, CHF).",
        "spx_impact": "Khoảng 30–40% doanh thu S&P 500 đến từ ngoài Mỹ; USD tăng quá nóng làm giảm lợi nhuận quy đổi và thắt chặt thanh khoản toàn cầu.",
        "schedule_label": "Giao dịch liên tục 24/5 (T2–T6 theo thị trường ngoại hối toàn cầu).",
    },
]

SPEC_BY_KEY: Dict[str, Dict[str, Any]] = {s["key"]: s for s in MACRO_INDICATOR_SPECS}


def _compute_transformed_series(
    observations: List[Tuple[str, float]],
    transform: str,
) -> Tuple[Optional[float], Optional[float], Optional[str], Optional[float], Optional[str]]:
    """
    Compute (latest_value, prev_value, latest_date, secondary_value, secondary_label)
    from a chronologically sorted list of (YYYY-MM-DD, float) observations.
    """
    if not observations:
        return None, None, None, None, None

    dates = [d for d, _ in observations]
    vals = [v for _, v in observations]

    if transform == "level":
        latest = vals[-1]
        prev = vals[-2] if len(vals) >= 2 else None
        return latest, prev, dates[-1], None, None

    if transform == "level_k":
        # Convert raw count (e.g. 220000) to thousands (220.0K)
        latest = vals[-1] / 1000.0
        prev = (vals[-2] / 1000.0) if len(vals) >= 2 else None
        return latest, prev, dates[-1], None, None

    if transform == "level_m":
        # JTSJOL is in thousands -> divide by 1000 for millions
        latest = vals[-1] / 1000.0
        prev = (vals[-2] / 1000.0) if len(vals) >= 2 else None
        return latest, prev, dates[-1], None, None

    if transform == "mom_diff":
        if len(vals) < 2:
            return None, None, dates[-1], None, None
        latest = vals[-1] - vals[-2]
        prev = (vals[-2] - vals[-3]) if len(vals) >= 3 else None
        return latest, prev, dates[-1], None, None

    if transform == "yoy":
        if len(vals) < 13 or vals[-13] == 0:
            return None, None, dates[-1], None, None
        latest = ((vals[-1] / vals[-13]) - 1.0) * 100.0
        prev = (((vals[-2] / vals[-14]) - 1.0) * 100.0) if len(vals) >= 14 and vals[-14] != 0 else None
        mom = (((vals[-1] / vals[-2]) - 1.0) * 100.0) if len(vals) >= 2 and vals[-2] != 0 else None
        return latest, prev, dates[-1], mom, "MoM"

    if transform == "mom":
        if len(vals) < 2 or vals[-2] == 0:
            return None, None, dates[-1], None, None
        latest = ((vals[-1] / vals[-2]) - 1.0) * 100.0
        prev = (((vals[-2] / vals[-3]) - 1.0) * 100.0) if len(vals) >= 3 and vals[-3] != 0 else None
        yoy = (((vals[-1] / vals[-13]) - 1.0) * 100.0) if len(vals) >= 13 and vals[-13] != 0 else None
        return latest, prev, dates[-1], yoy, "YoY"

    return vals[-1], (vals[-2] if len(vals) >= 2 else None), dates[-1], None, None


def _clean_api_key(raw: str) -> str:
    val = (raw or "").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def _sanitize_error_message(exc: Exception, api_key: str = "") -> str:
    """Return a log/UI-safe error summary without leaking FRED api_key."""
    resp = getattr(exc, "response", None)
    if resp is not None:
        status = getattr(resp, "status_code", None)
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict) and payload.get("error_message"):
                detail = str(payload["error_message"]).strip()
        except Exception:
            detail = ""
        if not detail:
            detail = str(getattr(resp, "reason", "") or "").strip()
        msg = f"HTTP {status}: {detail}" if detail else f"HTTP {status}"
    else:
        msg = f"{type(exc).__name__}: {exc}"
    if api_key:
        msg = msg.replace(api_key, "***")
    msg = re.sub(r"(api_key=)[^&\s'\"]+", r"\1***", msg, flags=re.IGNORECASE)
    return msg[:240]


class MacroProvider:
    """Fetches US macro economic indicators and FRED release calendar."""

    def __init__(self, api_key: Optional[str] = None, timeout: int = 30):
        env_key = os.getenv("FRED_API_KEY", "")
        raw_key = api_key if api_key is not None else (env_key or FRED_API_KEY)
        self.api_key = _clean_api_key(raw_key)
        self.base_url = FRED_API_BASE_URL.rstrip("/")
        self.timeout = timeout
        self._owner_thread = threading.get_ident()
        self._local = threading.local()
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "MarketRadar/1.0"})
        self._err_lock = threading.Lock()
        self.last_error: Optional[str] = None

    def _get_session(self) -> requests.Session:
        # Preserve self._session on the constructing thread (so tests mocking
        # provider._session.get work unchanged), and isolate worker threads.
        if threading.get_ident() == self._owner_thread:
            return self._session
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": "MarketRadar/1.0"})
            self._local.session = sess
        return sess

    def _record_error(self, message: str) -> None:
        with self._err_lock:
            if not self.last_error:
                self.last_error = message

    def _get_with_retry(self, url: str, params: Dict[str, Any], retries: int = 1) -> requests.Response:
        session = self._get_session()
        last_exc: Optional[Exception] = None
        for attempt in range(retries + 1):
            try:
                resp = session.get(url, params=params, timeout=self.timeout)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp
            except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError) as exc:
                last_exc = exc
                if attempt < retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise
        raise last_exc or RuntimeError("Request failed")

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key)

    def fetch_fred_observations(self, series_id: str, limit: int = 24) -> Tuple[List[Tuple[str, float]], str]:
        """
        Fetch recent observations for a FRED series.
        Uses FRED JSON API if api_key is configured; falls back to FRED public CSV.
        Returns (chronological list of (date, float), source_name).
        """
        if self.api_key:
            try:
                url = f"{self.base_url}/series/observations"
                params = {
                    "series_id": series_id,
                    "api_key": self.api_key,
                    "file_type": "json",
                    "sort_order": "desc",
                    "limit": limit,
                }
                resp = self._get_with_retry(url, params=params, retries=1)
                payload = resp.json()
                obs: List[Tuple[str, float]] = []
                for item in payload.get("observations", []):
                    raw_val = item.get("value", "")
                    if raw_val in ("", "."):
                        continue
                    try:
                        obs.append((str(item["date"]), float(raw_val)))
                    except (ValueError, KeyError, TypeError):
                        continue
                obs.sort(key=lambda x: x[0])
                if obs:
                    return obs, f"FRED API ({series_id})"
                self._record_error(f"FRED API ({series_id}): trả về rỗng")
            except Exception as exc:
                safe_err = _sanitize_error_message(exc, self.api_key)
                self._record_error(f"FRED API ({series_id}): {safe_err}")
                logger.warning(f"FRED API failed for {series_id}, falling back to public CSV: {safe_err}")

        # Public CSV fallback (no API key required); limit to recent ~2.2 years to avoid 70y downloads
        try:
            start_date = (date.today() - timedelta(days=800)).isoformat()
            resp = self._get_with_retry(
                FRED_CSV_URL,
                params={"id": series_id, "cosd": start_date},
                retries=1,
            )
            reader = csv.reader(io.StringIO(resp.text))
            next(reader, None)  # header
            obs = []
            for row in reader:
                if len(row) < 2:
                    continue
                d_str, raw_val = row[0].strip(), row[1].strip()
                if raw_val in ("", "."):
                    continue
                try:
                    obs.append((d_str, float(raw_val)))
                except ValueError:
                    continue
            if limit and len(obs) > limit:
                obs = obs[-limit:]
            if obs:
                return obs, f"FRED CSV ({series_id})"
            self._record_error(f"FRED CSV ({series_id}): trả về rỗng")
            return [], f"FRED ({series_id})"
        except Exception as exc:
            safe_err = _sanitize_error_message(exc, self.api_key)
            self._record_error(f"FRED CSV ({series_id}): {safe_err}")
            logger.warning(f"FRED CSV failed for {series_id}: {safe_err}")
            return [], f"FRED ({series_id})"

    def fetch_yfinance_series(self, ticker: str) -> Tuple[List[Tuple[str, float]], str]:
        """Fetch recent daily closes from Yahoo Finance."""
        try:
            df = yf.Ticker(ticker).history(period="1mo", interval="1d")
            if df is None or df.empty or "Close" not in df.columns:
                return [], f"Yahoo Finance ({ticker})"
            df = df.dropna(subset=["Close"])
            obs: List[Tuple[str, float]] = []
            for idx, row in df.iterrows():
                d_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
                obs.append((d_str, float(row["Close"])))
            obs.sort(key=lambda x: x[0])
            return obs, f"Yahoo Finance ({ticker})"
        except Exception as exc:
            logger.warning(f"yfinance failed for {ticker}: {exc}")
            return [], f"Yahoo Finance ({ticker})"

    def fetch_release_dates(self, release_id: int, ref_date: Optional[date] = None) -> Tuple[Optional[str], Optional[str]]:
        """
        Fetch (last_release_date, next_release_date) for a FRED release_id.
        Requires FRED_API_KEY.
        """
        if not self.api_key or not release_id:
            return None, None

        today = ref_date or date.today()
        today_str = today.isoformat()
        next_date: Optional[str] = None
        last_date: Optional[str] = None

        session = self._get_session()
        try:
            url = f"{self.base_url}/release/dates"
            # Upcoming scheduled release dates
            resp_next = session.get(
                url,
                params={
                    "release_id": release_id,
                    "api_key": self.api_key,
                    "file_type": "json",
                    "include_release_dates_with_no_data": "true",
                    "realtime_start": today_str,
                    "sort_order": "asc",
                    "limit": 10,
                },
                timeout=self.timeout,
            )
            resp_next.raise_for_status()
            for item in resp_next.json().get("release_dates", []):
                d_str = str(item.get("date", ""))
                if d_str >= today_str:
                    next_date = d_str
                    break
        except Exception as exc:
            safe_err = _sanitize_error_message(exc, self.api_key)
            self._record_error(f"FRED release/dates ({release_id}): {safe_err}")
            logger.debug(f"Could not fetch next release date for release_id={release_id}: {safe_err}")

        try:
            url = f"{self.base_url}/release/dates"
            resp_last = session.get(
                url,
                params={
                    "release_id": release_id,
                    "api_key": self.api_key,
                    "file_type": "json",
                    "include_release_dates_with_no_data": "false",
                    "sort_order": "desc",
                    "limit": 3,
                },
                timeout=self.timeout,
            )
            resp_last.raise_for_status()
            for item in resp_last.json().get("release_dates", []):
                d_str = str(item.get("date", ""))
                if d_str and d_str <= today_str:
                    last_date = d_str
                    break
        except Exception as exc:
            safe_err = _sanitize_error_message(exc, self.api_key)
            logger.debug(f"Could not fetch last release date for release_id={release_id}: {safe_err}")

        return last_date, next_date

    def _fetch_single_indicator(self, spec: Dict[str, Any], fetched_at_iso: str) -> Dict[str, Any]:
        obs: List[Tuple[str, float]] = []
        source_used = ""

        if spec["source_type"] == "yfinance" and spec.get("yfinance_ticker"):
            obs, source_used = self.fetch_yfinance_series(spec["yfinance_ticker"])
            if not obs and spec.get("fred_series_id"):
                obs, source_used = self.fetch_fred_observations(spec["fred_series_id"], limit=24)
        else:
            obs, source_used = self.fetch_fred_observations(spec["fred_series_id"], limit=24)

        latest, prev, obs_date, sec_val, sec_label = _compute_transformed_series(obs, spec["transform"])
        delta = (latest - prev) if (latest is not None and prev is not None) else None

        return {
            "key": spec["key"],
            "label": spec["label"],
            "group_key": spec["group"],
            "series_id": spec.get("yfinance_ticker") if source_used.startswith("Yahoo") else spec.get("fred_series_id", ""),
            "fred_release_id": spec.get("fred_release_id"),
            "value": round(latest, 4) if latest is not None else None,
            "prev_value": round(prev, 4) if prev is not None else None,
            "delta": round(delta, 4) if delta is not None else None,
            "secondary_value": round(sec_val, 4) if sec_val is not None else None,
            "secondary_label": sec_label,
            "unit": spec["unit"],
            "delta_unit": spec["delta_unit"],
            "delta_scale": spec.get("delta_scale", 1.0),
            "observation_date": obs_date,
            "last_release_date": None,
            "next_release_date": None,
            "fetched_at": fetched_at_iso,
            "source": source_used,
            "status": "valid" if latest is not None else "unavailable",
        }

    def fetch_all(self, max_workers: int = 2) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Fetch all configured macro indicators + unique FRED release dates in parallel.
        Returns (indicator_records, release_records).
        """
        fetched_at_iso = datetime.now(timezone.utc).astimezone(VN_TZ).strftime("%Y-%m-%d %H:%M ICT")
        self.last_error = None

        # 1. Fetch indicator observations in parallel
        results_by_key: Dict[str, Dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            future_map = {
                pool.submit(self._fetch_single_indicator, spec, fetched_at_iso): spec["key"]
                for spec in MACRO_INDICATOR_SPECS
            }
            for fut in as_completed(future_map):
                key = future_map[fut]
                try:
                    results_by_key[key] = fut.result()
                except Exception as exc:
                    logger.warning(f"Failed fetching macro indicator {key}: {exc}")

        # 2. Fetch unique FRED release dates if api_key is present
        unique_releases: Dict[int, str] = {}
        for spec in MACRO_INDICATOR_SPECS:
            rid = spec.get("fred_release_id")
            if rid and rid not in unique_releases:
                unique_releases[rid] = spec.get("fred_release_name", f"Release {rid}")

        release_records: List[Dict[str, Any]] = []
        release_dates_map: Dict[int, Tuple[Optional[str], Optional[str]]] = {}

        if self.api_key and unique_releases:
            with ThreadPoolExecutor(max_workers=min(max_workers, len(unique_releases))) as pool:
                rfut_map = {
                    pool.submit(self.fetch_release_dates, rid): rid
                    for rid in unique_releases
                }
                for fut in as_completed(rfut_map):
                    rid = rfut_map[fut]
                    try:
                        last_d, next_d = fut.result()
                        release_dates_map[rid] = (last_d, next_d)
                        release_records.append({
                            "release_id": rid,
                            "release_name": unique_releases[rid],
                            "last_release_date": last_d,
                            "next_release_date": next_d,
                            "fetched_at": fetched_at_iso,
                        })
                    except Exception as exc:
                        logger.warning(f"Failed fetching release dates for {rid}: {exc}")

        # 3. Merge release dates back into indicators in canonical spec order
        ordered_indicators: List[Dict[str, Any]] = []
        for spec in MACRO_INDICATOR_SPECS:
            rec = results_by_key.get(spec["key"])
            if not rec:
                continue
            rid = spec.get("fred_release_id")
            if rid and rid in release_dates_map:
                rec["last_release_date"], rec["next_release_date"] = release_dates_map[rid]
            ordered_indicators.append(rec)

        release_records.sort(key=lambda r: (r["next_release_date"] or "9999-99-99", r["release_name"]))
        return ordered_indicators, release_records
