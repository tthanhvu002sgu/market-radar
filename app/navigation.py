"""Compact 6-group navigation with backward-compatible leaf route IDs.

Sidebar shows 6 top-level groups. Grouped views switch via an in-page
segmented control (Level 2), while `active_page` keeps stable leaf route IDs
so existing cross-links and workflow contracts continue to work unchanged.
"""
from typing import Dict, List, Optional, Tuple

DEFAULT_PAGE = "Thị trường"

# Ordered mapping from Level-1 group ID -> default leaf view ID
GROUP_DEFAULTS: Dict[str, str] = {
    "Thị trường": "Thị trường",
    "Ngành & nhóm ngành": "Ngành",
    "Cơ hội": "Ứng viên",
    "Phiên & sự kiện": "Tổng hợp phiên",
    "Rà soát": "Luồng rà soát",
    "Hệ thống": "Dữ liệu & vận hành",
}


def build_nav_groups(unread_count: int = 0, candidate_count: int = 0, base_count: int = 0) -> List[Dict]:
    """Return the 6 primary sidebar groups and their Level-2 sub-views."""
    session_badge = f" ({unread_count})" if unread_count > 0 else ""
    total_opps = candidate_count + base_count
    opp_label = f"Cơ hội ({total_opps})" if total_opps > 0 else "Cơ hội"
    session_label = f"Phiên & sự kiện{session_badge}"

    return [
        {
            "id": "Thị trường",
            "label": "Thị trường",
            "default_page": "Thị trường",
            "items": [("Thị trường", "Thị trường")],
        },
        {
            "id": "Ngành & nhóm ngành",
            "label": "Ngành & nhóm ngành",
            "default_page": "Ngành",
            "items": [
                ("Ngành", "11 ngành GICS"),
                ("Nhóm ngành", "127 nhóm ngành"),
            ],
        },
        {
            "id": "Cơ hội",
            "label": opp_label,
            "default_page": "Ứng viên",
            "items": [
                ("Ứng viên", f"Ứng viên ({candidate_count})" if candidate_count > 0 else "Ứng viên"),
                ("Nền giá & bứt phá", f"Nền giá & bứt phá ({base_count})" if base_count > 0 else "Nền giá & bứt phá"),
                ("Dòng tiền OFI", "Dòng tiền OFI"),
            ],
        },
        {
            "id": "Phiên & sự kiện",
            "label": session_label,
            "default_page": "Tổng hợp phiên",
            "items": [
                ("Tổng hợp phiên", f"Tổng hợp phiên{session_badge}"),
                ("Thay đổi giữa phiên", "Thay đổi giữa phiên"),
                ("Lịch BCTC", "Lịch BCTC"),
            ],
        },
        {
            "id": "Rà soát",
            "label": "Rà soát",
            "default_page": "Luồng rà soát",
            "items": [
                ("Luồng rà soát", "Luồng 6 bước"),
                ("Chất lượng tín hiệu", "Chất lượng tín hiệu"),
            ],
        },
        {
            "id": "Hệ thống",
            "label": "Hệ thống",
            "default_page": "Dữ liệu & vận hành",
            "items": [("Dữ liệu & vận hành", "Dữ liệu & vận hành")],
        },
    ]


def build_nav_sections(unread_count: int = 0, candidate_count: int = 0, base_count: int = 0) -> List[Dict]:
    """Compatibility helper returning a single clean section of top-level groups."""
    groups = build_nav_groups(unread_count, candidate_count, base_count)
    return [
        {
            "category": "Điều hướng",
            "items": [(g["default_page"], g["label"]) for g in groups],
        }
    ]


def page_to_group_id(page_id: str) -> str:
    """Resolve any leaf route ID or group ID to its Level-1 group ID."""
    if page_id in GROUP_DEFAULTS:
        return page_id
    for group in build_nav_groups():
        if any(pid == page_id for pid, _ in group["items"]):
            return group["id"]
    return DEFAULT_PAGE


def get_group_for_page(page_id: str, unread_count: int = 0, candidate_count: int = 0, base_count: int = 0) -> Dict:
    """Return the full Level-1 group dict containing `page_id`."""
    gid = page_to_group_id(page_id)
    for group in build_nav_groups(unread_count, candidate_count, base_count):
        if group["id"] == gid:
            return group
    return build_nav_groups(unread_count, candidate_count, base_count)[0]


def group_ids() -> List[str]:
    return [g["id"] for g in build_nav_groups()]


def page_ids() -> List[str]:
    """Return all supported leaf route IDs in canonical order."""
    return [pid for g in build_nav_groups() for pid, _ in g["items"]]


def resolve_initial_page(state) -> str:
    """Resolve and normalize the initial/active leaf route ID without overriding valid selections."""
    active = state.get("active_page")
    if active in GROUP_DEFAULTS:
        active = GROUP_DEFAULTS[active]
    if active not in page_ids() or (state.get("nav_home_version") != "market_v1" and active == "Tổng hợp phiên"):
        active = DEFAULT_PAGE
    state["active_page"] = active
    state["nav_home_version"] = "market_v1"
    return active


def resolve_route(page_id: str) -> Tuple[str, str]:
    """Return `(group_id, leaf_page_id)` for any legacy leaf or group ID."""
    leaf = GROUP_DEFAULTS.get(page_id, page_id)
    if leaf not in page_ids():
        leaf = DEFAULT_PAGE
    return page_to_group_id(leaf), leaf
