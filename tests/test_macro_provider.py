from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from analytics.macro_regime import evaluate_macro_regime
from app.components.macro_panel import (
    build_indicator_tooltip,
    format_indicator_delta,
    format_indicator_value,
)
from providers.macro_provider import (
    MACRO_INDICATOR_SPECS,
    SPEC_BY_KEY,
    MacroProvider,
    _compute_transformed_series,
)
from storage.database import init_db
from storage.repository import MarketRadarRepository


def test_all_macro_specs_have_required_tooltip_metadata():
    assert len(MACRO_INDICATOR_SPECS) >= 18
    keys = set()
    for spec in MACRO_INDICATOR_SPECS:
        assert spec["key"] not in keys
        keys.add(spec["key"])
        assert spec["label"].strip()
        assert spec["description"].strip()
        assert spec["spx_impact"].strip()
        assert spec["schedule_label"].strip()


def test_compute_transformed_series_variants():
    # level
    obs = [("2026-01-01", 4.10), ("2026-01-02", 4.25)]
    val, prev, d, sec, sec_lbl = _compute_transformed_series(obs, "level")
    assert val == pytest.approx(4.25)
    assert prev == pytest.approx(4.10)
    assert d == "2026-01-02"
    assert sec is None and sec_lbl is None

    # level_k (Jobless Claims)
    obs_k = [("2026-01-01", 215000.0), ("2026-01-08", 222000.0)]
    val, prev, _, _, _ = _compute_transformed_series(obs_k, "level_k")
    assert val == pytest.approx(222.0)
    assert prev == pytest.approx(215.0)

    # mom_diff (NFP)
    obs_nfp = [("2026-01-01", 158000.0), ("2026-02-01", 158150.0), ("2026-03-01", 158360.0)]
    val, prev, d, _, _ = _compute_transformed_series(obs_nfp, "mom_diff")
    assert val == pytest.approx(210.0)
    assert prev == pytest.approx(150.0)
    assert d == "2026-03-01"

    # yoy + secondary mom (CPI)
    obs_yoy = [(f"2025-{m:02d}-01", 100.0 + m) for m in range(1, 13)] + [
        ("2026-01-01", 104.03),
        ("2026-02-01", 105.06),
    ]
    val, prev, d, mom, sec_lbl = _compute_transformed_series(obs_yoy, "yoy")
    assert d == "2026-02-01"
    assert val == pytest.approx(((105.06 / 102.0) - 1.0) * 100.0)
    assert prev == pytest.approx(((104.03 / 101.0) - 1.0) * 100.0)
    assert sec_lbl == "MoM"
    assert mom == pytest.approx(((105.06 / 104.03) - 1.0) * 100.0)


def test_fred_csv_fallback_and_release_dates():
    provider = MacroProvider(api_key="test_key")

    mock_json_resp = MagicMock()
    mock_json_resp.raise_for_status.return_value = None
    mock_json_resp.json.return_value = {
        "observations": [
            {"date": "2026-11-01", "value": "3.20"},
            {"date": "2026-10-01", "value": "."},
            {"date": "2026-09-01", "value": "3.10"},
        ]
    }
    with patch.object(provider._session, "get", return_value=mock_json_resp):
        obs, src = provider.fetch_fred_observations("UNRATE", limit=5)
    assert src == "FRED API (UNRATE)"
    assert obs == [("2026-09-01", 3.10), ("2026-11-01", 3.20)]

    # Test CSV fallback when no API key
    provider_no_key = MacroProvider(api_key="")
    mock_csv_resp = MagicMock()
    mock_csv_resp.raise_for_status.return_value = None
    mock_csv_resp.text = "observation_date,UNRATE\n2026-09-01,3.9\n2026-10-01,.\n2026-11-01,4.1\n"
    with patch.object(provider_no_key._session, "get", return_value=mock_csv_resp):
        obs_csv, src_csv = provider_no_key.fetch_fred_observations("UNRATE", limit=5)
    assert src_csv == "FRED CSV (UNRATE)"
    assert obs_csv == [("2026-09-01", 3.9), ("2026-11-01", 4.1)]

    # Test release dates fetch with API key
    resp_next = MagicMock()
    resp_next.raise_for_status.return_value = None
    resp_next.json.return_value = {"release_dates": [{"date": "2027-01-13"}]}
    resp_last = MagicMock()
    resp_last.raise_for_status.return_value = None
    resp_last.json.return_value = {"release_dates": [{"date": "2026-12-10"}]}

    with patch.object(provider._session, "get", side_effect=[resp_next, resp_last]):
        last_d, next_d = provider.fetch_release_dates(10, ref_date=date(2026, 12, 19))
    assert last_d == "2026-12-10"
    assert next_d == "2027-01-13"


def test_repository_macro_persistence_and_coalesce(tmp_path):
    db_file = tmp_path / "test_macro.db"
    init_db(db_file)
    repo = MarketRadarRepository(db_file)

    indicators = [
        {
            "key": "cpi_yoy",
            "label": "CPI (YoY)",
            "group_key": "inflation",
            "series_id": "CPIAUCSL",
            "fred_release_id": 10,
            "value": 2.65,
            "prev_value": 2.75,
            "delta": -0.10,
            "secondary_value": 0.20,
            "secondary_label": "MoM",
            "unit": "%",
            "delta_unit": "% pts",
            "delta_scale": 1.0,
            "observation_date": "2026-11-01",
            "last_release_date": "2026-12-10",
            "next_release_date": "2027-01-13",
            "fetched_at": "2026-12-19 14:00 ICT",
            "source": "FRED API (CPIAUCSL)",
            "status": "valid",
        }
    ]
    releases = [
        {
            "release_id": 10,
            "release_name": "CPI (Lạm phát tiêu dùng)",
            "last_release_date": "2026-12-10",
            "next_release_date": "2027-01-13",
            "fetched_at": "2026-12-19 14:00 ICT",
        }
    ]
    assert repo.save_macro_data(indicators, releases) == 1
    saved = repo.get_macro_indicators()
    assert len(saved) == 1
    assert saved[0]["value"] == pytest.approx(2.65)
    assert saved[0]["next_release_date"] == "2027-01-13"

    saved_rel = repo.get_macro_releases()
    assert len(saved_rel) == 1
    assert saved_rel[0]["release_id"] == 10

    # Upsert with value=None should preserve previous valid value via COALESCE
    failed_update = [{**indicators[0], "value": None, "status": "unavailable"}]
    repo.save_macro_data(failed_update)
    after = repo.get_macro_indicators()
    assert after[0]["value"] == pytest.approx(2.65)
    assert after[0]["status"] == "valid"


def test_macro_regime_evaluation():
    risk_on = evaluate_macro_regime([
        {"key": "vix", "value": 13.5},
        {"key": "hy_spread", "value": 3.0},
        {"key": "core_pce_yoy", "value": 2.3, "delta": -0.1},
        {"key": "jobless_claims", "value": 210.0},
        {"key": "gdp_qoq", "value": 2.6},
    ])
    assert "Risk-On" in risk_on["label"]
    assert risk_on["score"] >= 2

    caution = evaluate_macro_regime([
        {"key": "vix", "value": 28.0},
        {"key": "hy_spread", "value": 5.4},
        {"key": "core_pce_yoy", "value": 3.6, "delta": 0.2},
        {"key": "gdp_qoq", "value": -0.5},
    ])
    assert "Thận trọng" in caution["label"]
    assert caution["score"] <= -2


def test_tooltip_and_formatting():
    rec = {
        "key": "cpi_yoy",
        "label": "CPI (YoY)",
        "value": 2.65,
        "delta": -0.10,
        "delta_scale": 1.0,
        "delta_unit": "% pts",
        "secondary_value": 0.20,
        "secondary_label": "MoM",
        "unit": "%",
        "observation_date": "2026-11-01",
        "last_release_date": "2026-12-10",
        "next_release_date": "2027-01-13",
        "fetched_at": "2026-12-19 14:00 ICT",
        "source": "FRED API (CPIAUCSL)",
    }
    assert format_indicator_value(rec) == "2.65%"
    assert format_indicator_delta(rec) == "-0.10 pts (MoM +0.20%)"

    tooltip = build_indicator_tooltip(rec, SPEC_BY_KEY["cpi_yoy"])
    assert "Nó là gì" in tooltip
    assert "Tác động SPX" in tooltip
    assert "Lịch cập nhật" in tooltip
    assert "2026-11-01" in tooltip
    assert "2027-01-13" in tooltip
    assert "2026-12-19 14:00 ICT" in tooltip

    # When next_release_date is missing and api key is configured, don't ask to configure it
    rec_no_rel = {**rec, "next_release_date": None}
    tooltip_has_key = build_indicator_tooltip(rec_no_rel, SPEC_BY_KEY["cpi_yoy"], has_api_key=True)
    assert "Cần cấu hình `FRED_API_KEY`" not in tooltip_has_key
    assert "Chưa tải được lịch từ FRED" in tooltip_has_key


def test_fred_error_sanitization_and_last_error():
    import requests
    from providers.macro_provider import _clean_api_key, _sanitize_error_message

    secret = "abcdef1234567890abcdef1234567890"
    assert _clean_api_key(f'  "{secret}"  ') == secret
    assert _clean_api_key(f"'{secret}'") == secret

    resp = MagicMock()
    resp.status_code = 400
    resp.reason = "Bad Request"
    resp.json.return_value = {"error_code": 400, "error_message": "Bad Request. The value for variable api_key is not registered."}
    exc = requests.HTTPError(f"400 Client Error for url: https://api.stlouisfed.org/fred?api_key={secret}", response=resp)
    safe = _sanitize_error_message(exc, secret)
    assert secret not in safe
    assert "HTTP 400" in safe
    assert "not registered" in safe

    provider = MacroProvider(api_key=f'"{secret}"')
    assert provider.api_key == secret
    with patch.object(provider._session, "get", side_effect=exc):
        obs, src = provider.fetch_fred_observations("DFF", limit=5)
    assert obs == []
    assert src == "FRED (DFF)"
    assert provider.last_error is not None
    assert secret not in provider.last_error
    assert "HTTP 400" in provider.last_error


def test_every_macro_indicator_has_spx_delta_color():
    from app.components.macro_panel import _delta_color_for

    for spec in MACRO_INDICATOR_SPECS:
        color = _delta_color_for(spec["key"])
        assert color in ("normal", "inverse"), f"Missing SPX direction color for {spec['key']}"
    assert _delta_color_for("gdp_qoq") == "normal"
    assert _delta_color_for("yield_curve_10y2y") == "normal"
    assert _delta_color_for("us10y") == "inverse"
    assert _delta_color_for("fed_funds") == "inverse"
    assert _delta_color_for("dxy") == "inverse"
