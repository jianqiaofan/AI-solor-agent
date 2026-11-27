"""设计案例的锁定状态。

draft 是还没定下来的草稿，confirmed 是参数齐了、可以拿来算的定稿。
状态不靠人手点，而是按参数齐不齐自动升降：
补齐了升成 confirmed，改空了又降回 draft。

这个模块不认识别的模块，case_edit 和 load_check 都从这里取规则。
"""

from __future__ import annotations

from typing import Any

DRAFT = "draft"
CONFIRMED = "confirmed"

ASCE = "USA(ASCE7-16)"
EURO = "Europe(Eurocode 1991-4)"

_ASCE_AVERAGING = "3 s gust"
_EN_AVERAGING = "10 min mean"

_TERRAIN = ("0", "I", "II", "III", "IV")
_RISK = ("I", "II", "III", "IV")
_EXPOSURE = ("windswept", "normal", "sheltered")
_SPEED_UNITS = ("m/s", "km/h", "mph")
_SNOW_UNITS = ("KN/m2", "psf")

# 两种规范都要的。风、雪、组件自重三样都靠这些。
_COMMON = (
    "site.wind_speed",
    "site.wind_speed_unit",
    "site.snow_load",
    "site.snow_load_unit",
    "geometry.module_length_mm",
    "geometry.module_width_mm",
    "geometry.ground_clearance_mm",
    "geometry.module_weight_kg",
)
# ASCE 7-16 用风险类别定雪荷载的形状系数。
_ASCE_ONLY = ("site.risk_category",)
# Eurocode 用地形类别定风，用暴露条件定雪。
_EURO_ONLY = ("site.terrain_category", "site.snow_exposure")

_LABELS = {
    "site.design_code": "设计规范",
    "site.wind_speed": "风速",
    "site.wind_speed_unit": "风速单位",
    "site.wind_speed_averaging": "风速时距",
    "site.snow_load": "雪荷载",
    "site.snow_load_unit": "雪荷载单位",
    "site.risk_category": "风险类别",
    "site.terrain_category": "地形类别",
    "site.snow_exposure": "雪荷载暴露条件",
    "geometry.module_length_mm": "组件长度",
    "geometry.module_width_mm": "组件宽度",
    "geometry.ground_clearance_mm": "组件下沿离地高度",
    "geometry.module_weight_kg": "组件重量",
}


def code_of(case: dict[str, Any]) -> str | None:
    """案例上的设计规范。"""
    site = case.get("site") if isinstance(case.get("site"), dict) else {}
    value = site.get("design_code") or case.get("code_pack")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def required_keys(code: str | None) -> list[str]:
    """按设计规范，算荷载要哪些参数。"""
    keys = ["site.design_code"]
    keys.extend(_COMMON)
    # 风速时距要跟规范对上，两个规范都要。
    keys.append("site.wind_speed_averaging")
    if code == ASCE:
        keys.extend(_ASCE_ONLY)
    elif code == EURO:
        keys.extend(_EURO_ONLY)
    return keys


def missing_keys(case: dict[str, Any]) -> list[str]:
    """还缺哪些参数。空列表表示齐了。"""
    code = code_of(case)
    missing: list[str] = []
    for key in required_keys(code):
        if not _satisfied(case, key, code):
            missing.append(key)
    return missing


def supported(code: str | None) -> bool:
    """这个规范现在能不能算荷载。

    只认 USA(ASCE7-16) 和 Europe(Eurocode 1991-4)。
    """
    return code in (ASCE, EURO)


def evaluate(case: dict[str, Any]) -> tuple[str, list[str]]:
    """返回 (状态, 还缺哪些参数)。"""
    missing = missing_keys(case)
    # 规范还没定下来，或者定的规范现在算不了，都不算齐。
    if not supported(code_of(case)):
        return DRAFT, missing
    return (DRAFT if missing else CONFIRMED), missing


def status_of(case: dict[str, Any]) -> str:
    """案例现在该是什么状态。"""
    status, _missing = evaluate(case)
    return status


def describe(keys: list[str]) -> str:
    """把缺的参数说成人话。"""
    if not keys:
        return ""
    names = "、".join(_LABELS.get(key, key) for key in keys)
    return f"{names}是空的。"


def describe_code(code: str | None) -> str:
    """设计规范定不下来时，说明现在认哪两个。"""
    if supported(code):
        return ""
    if not code:
        return "设计规范还没定下来。现在只能算 USA(ASCE7-16) 和 Europe(Eurocode 1991-4)。"
    return (
        f"设计规范 {code} 现在算不了。"
        "现在只能算 USA(ASCE7-16) 和 Europe(Eurocode 1991-4)。"
    )


def _satisfied(case: dict[str, Any], key: str, code: str | None) -> bool:
    value = lookup(case, key)
    if key == "site.design_code":
        return isinstance(value, str) and bool(value.strip())
    if key == "site.wind_speed":
        return _positive(value)
    if key == "site.wind_speed_unit":
        return value in _SPEED_UNITS
    if key == "site.snow_load":
        return _number(value) is not None and float(value) >= 0
    if key == "site.snow_load_unit":
        return value in _SNOW_UNITS
    if key == "site.wind_speed_averaging":
        return _averaging_ok(value, code)
    if key == "site.risk_category":
        return value in _RISK
    if key == "site.terrain_category":
        return value in _TERRAIN
    if key == "site.snow_exposure":
        return value in _EXPOSURE
    if key == "geometry.module_weight_kg":
        return _positive(value)
    if key == "geometry.ground_clearance_mm":
        return _number(value) is not None and float(value) >= 0
    # 组件长和宽要大于零。
    return _positive(value)


def _averaging_ok(value: Any, code: str | None) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    if code == ASCE:
        return value == _ASCE_AVERAGING
    if code == EURO:
        return value == _EN_AVERAGING
    # 规范还没定下来时，时距先记着，不算缺。
    return True


def _positive(value: Any) -> bool:
    number = _number(value)
    return number is not None and number > 0


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def lookup(target: dict[str, Any], dotted: str) -> Any:
    cursor: Any = target
    for part in dotted.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor
