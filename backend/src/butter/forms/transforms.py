import re
from datetime import date, datetime
from typing import Any, Callable


class TransformError(Exception):
    """Raised when a transform is missing or fails."""


_REGISTRY: dict[str, Callable[[Any], str]] = {}


def register(name: str) -> Callable[[Callable[[Any], str]], Callable[[Any], str]]:
    def deco(fn: Callable[[Any], str]) -> Callable[[Any], str]:
        _REGISTRY[name] = fn
        return fn
    return deco


def apply(name: str, value: Any) -> str:
    if name not in _REGISTRY:
        raise TransformError(f"unknown transform: {name}")
    return _REGISTRY[name](value)


@register("identity")
def _identity(v: Any) -> str:
    return "" if v is None else str(v)


@register("currency_usd")
def _currency_usd(v: Any) -> str:
    if v is None:
        return ""
    n = int(v)
    return f"${n:,}"


@register("date_mdy")
def _date_mdy(v: Any) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, date) and not isinstance(v, datetime):
        d = v
    elif isinstance(v, datetime):
        d = v.date()
    elif isinstance(v, str):
        d = date.fromisoformat(v[:10])
    else:
        raise TransformError(f"date_mdy cannot handle {type(v).__name__}")
    return d.strftime("%m/%d/%Y")


@register("integer_with_commas")
def _integer_with_commas(v: Any) -> str:
    if v is None:
        return ""
    return f"{int(v):,}"


@register("uppercase")
def _uppercase(v: Any) -> str:
    return "" if v is None else str(v).upper()


@register("lowercase")
def _lowercase(v: Any) -> str:
    return "" if v is None else str(v).lower()


@register("boolean_yes_no")
def _boolean_yes_no(v: Any) -> str:
    if v is None:
        return ""
    return "Yes" if bool(v) else "No"


@register("phone_us")
def _phone_us(v: Any) -> str:
    if v is None or v == "":
        return ""
    digits = re.sub(r"\D", "", str(v))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return str(v)
    return f"({digits[0:3]}) {digits[3:6]}-{digits[6:10]}"
