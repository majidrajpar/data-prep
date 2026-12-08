"""Map a user CSV onto a type's labels and write an analysis-ready table."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
NULL_TOKENS = {"", "null", "n/a", "#n/a", "none", "nan", "-", "--"}
SCIENCE_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?[eE][+-]?\d+$")
THOUSANDS_RE = re.compile(r"^\d{1,3}([.,]\d{3})+$")


class PrepareError(ValueError):
    pass


def prepare(frame: pd.DataFrame, spec: dict, mapping: dict[str, str]) -> dict:
    """Return clean, log, and quarantine frames plus summary counts.

    mapping maps each label name to a source column. An empty string leaves
    an optional label unmapped.
    """
    labels = spec["labels"]
    by_name = {label["name"]: label for label in labels}
    _validate_mapping(frame, labels, mapping)

    clean_rows: list[dict] = []
    log_rows: list[dict] = []
    quarantine_rows: list[dict] = []
    seen_keys: set[str] = set()
    seen_names: dict[str, set[str]] = {}
    key_name = spec["key"]

    for position, (_, source) in enumerate(frame.iterrows()):
        source_row = position + 2
        cleaned: dict[str, str] = {}
        row_log: list[dict] = []
        reason = ""
        reason_label = ""
        reason_raw = ""

        for label in labels:
            name = label["name"]
            source_col = mapping.get(name, "")
            if not source_col:
                cleaned[name] = ""
                continue
            raw = source[source_col]
            raw_text = "" if pd.isna(raw) else str(raw)
            value, rule, failed = _apply(label, raw_text)
            if failed:
                reason = failed
                reason_label = name
                reason_raw = raw_text
                break
            cleaned[name] = value
            if rule:
                row_log.append(
                    {
                        "source_row": source_row,
                        "label": name,
                        "before": raw_text,
                        "after": value,
                        "rule": rule,
                    }
                )

        if not reason:
            reason, reason_label, reason_raw = _date_order(spec, cleaned)
        if reason:
            quarantine_rows.append(
                {
                    "source_row": source_row,
                    "label": reason_label,
                    "raw_value": reason_raw,
                    "reason": reason,
                }
            )
            continue

        key_value = cleaned[key_name]
        key_identity = re.sub(r"[^a-z0-9]", "", key_value.casefold())
        if not key_identity:
            quarantine_rows.append(
                {
                    "source_row": source_row,
                    "label": key_name,
                    "raw_value": key_value,
                    "reason": "blank_required",
                }
            )
            continue
        if key_identity in seen_keys:
            quarantine_rows.append(
                {
                    "source_row": source_row,
                    "label": key_name,
                    "raw_value": key_value,
                    "reason": "duplicate_key",
                }
            )
            log_rows.append(
                {
                    "source_row": source_row,
                    "label": key_name,
                    "before": key_value,
                    "after": "",
                    "rule": "duplicate_key",
                }
            )
            continue

        name_reason, name_label, name_raw = _unique_name(spec, cleaned, seen_names)
        if name_reason:
            quarantine_rows.append(
                {
                    "source_row": source_row,
                    "label": name_label,
                    "raw_value": name_raw,
                    "reason": name_reason,
                }
            )
            continue

        seen_keys.add(key_identity)
        clean_rows.append(cleaned)
        log_rows.extend(row_log)

    columns = [label["name"] for label in labels]
    clean = pd.DataFrame(clean_rows, columns=columns)
    log = pd.DataFrame(log_rows, columns=["source_row", "label", "before", "after", "rule"])
    quarantine = pd.DataFrame(
        quarantine_rows, columns=["source_row", "label", "raw_value", "reason"]
    )
    return {
        "clean": clean,
        "log": log,
        "quarantine": quarantine,
        "summary": {
            "rows_in": int(len(frame)),
            "rows_kept": int(len(clean)),
            "rows_quarantined": int(len(quarantine)),
            "cells_changed": int((log["rule"] != "duplicate_key").sum()) if len(log) else 0,
            "type_id": spec["id"],
        },
        "labels": by_name,
    }


def _validate_mapping(frame: pd.DataFrame, labels: list[dict], mapping: dict[str, str]) -> None:
    known = {label["name"] for label in labels}
    unknown = sorted(set(mapping) - known)
    if unknown:
        raise PrepareError(f"Unknown label: {unknown[0]}")
    used: dict[str, str] = {}
    for label in labels:
        source = (mapping.get(label["name"]) or "").strip()
        if label["required"] and not source:
            raise PrepareError(f"Required label '{label['name']}' is not mapped")
        if not source:
            continue
        if source not in frame.columns:
            raise PrepareError(f"Column '{source}' is not in the file")
        if source in used:
            raise PrepareError(
                f"Column '{source}' is mapped to both '{used[source]}' and '{label['name']}'"
            )
        used[source] = label["name"]


def _apply(label: dict, raw_text: str) -> tuple[str, str, str]:
    """Return (value, rule, failure_reason). failure_reason is empty on success."""
    kind = label["kind"]
    stripped = _collapse(raw_text)
    if stripped.casefold() in NULL_TOKENS:
        stripped = ""
    if kind == "text":
        if label["required"] and stripped == "":
            return "", "", "blank_required"
        if stripped != raw_text:
            return stripped, "trim", ""
        return stripped, "", ""
    if kind == "date":
        if stripped == "":
            if label["required"]:
                return "", "", "blank_required"
            return "", "", ""
        parsed, failed = _parse_date(stripped)
        if failed:
            return "", "", failed
        rule = "date_iso" if parsed != raw_text else ""
        return parsed or "", rule, ""
    if kind == "amount":
        if stripped == "":
            if label["required"]:
                return "", "", "blank_required"
            return "", "", ""
        parsed, failed = _parse_amount(stripped)
        if failed:
            return "", "", failed
        rule = "amount" if parsed != raw_text else ""
        return parsed or "", rule, ""
    if kind == "category":
        if stripped == "":
            if label["required"]:
                return "", "", "blank_required"
            return "", "", ""
        aliases = {str(k).casefold(): v for k, v in (label.get("aliases") or {}).items()}
        canonical = aliases.get(stripped.casefold())
        if canonical is None:
            canonical = next((value for value in aliases.values() if value.casefold() == stripped.casefold()), None)
        if canonical is not None:
            rule = "category_alias" if canonical != raw_text else ""
            return canonical, rule, ""
        if aliases:
            return "", "", "unknown_category"
        if stripped != raw_text:
            return stripped, "trim", ""
        return stripped, "", ""
    return stripped, "", ""


def _date_order(spec: dict, cleaned: dict[str, str]) -> tuple[str, str, str]:
    for check in spec.get("checks") or []:
        if check.get("rule") != "date_order":
            continue
        earlier = cleaned.get(check["earlier"], "")
        later = cleaned.get(check["later"], "")
        if earlier and later and later < earlier:
            return "date_order", check["later"], later
    return "", "", ""


def _unique_name(spec: dict, cleaned: dict[str, str], seen_names: dict[str, set[str]]) -> tuple[str, str, str]:
    for label in spec["labels"]:
        if not label.get("unique_name"):
            continue
        value = cleaned.get(label["name"], "")
        identity = _name_identity(value)
        if not identity:
            continue
        seen = seen_names.setdefault(label["name"], set())
        if identity in seen:
            return "duplicate_name", label["name"], value
        seen.add(identity)
    return "", "", ""


def _name_identity(value: str) -> str:
    text = re.sub(r"[^a-z0-9\s]", " ", value.casefold())
    words: list[str] = []
    letters = ""
    for part in text.split():
        if len(part) == 1:
            letters += part
            continue
        if letters:
            words.append(letters)
            letters = ""
        words.append(part)
    if letters:
        words.append(letters)
    suffixes = {"llc", "ltd", "inc", "corp", "co", "limited", "company"}
    return " ".join(part for part in words if part not in suffixes)


def _collapse(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\u00a0", " ")).strip()


def _parse_date(value: str) -> tuple[str | None, str]:
    """Return an ISO date, or a reason when the value is invalid or ambiguous.

    A numeric date is ambiguous when both the day and the month are 12 or less.
    A two-digit year and an Excel serial are ambiguous too. A month name fixes the order.
    """
    text = _collapse(value)
    if re.fullmatch(r"\d{5}", text):
        return None, "ambiguous_date"
    if re.search(r"[A-Za-z]", text):
        return _parse_named_month(text)
    year_first = re.fullmatch(
        r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T](\d{2}):(\d{2})(?::\d{2})?)?",
        text,
    )
    if year_first:
        return _valid_ymd(int(year_first.group(1)), int(year_first.group(2)), int(year_first.group(3)))
    if re.fullmatch(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?", text):
        return None, "ambiguous_date"
    day_first = re.fullmatch(
        r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ T]\d{2}:\d{2}(?::\d{2})?)?",
        text,
    )
    if not day_first:
        return None, "unparseable_date"
    first, second, year = int(day_first.group(1)), int(day_first.group(2)), int(day_first.group(3))
    if first > 12 and second > 12:
        return None, "unparseable_date"
    if first <= 12 and second <= 12:
        return None, "ambiguous_date"
    if first > 12:
        return _valid_ymd(year, second, first)
    return _valid_ymd(year, first, second)


def _parse_named_month(value: str) -> tuple[str | None, str]:
    match = re.fullmatch(
        r"(\d{1,2})[ -]([A-Za-z]{3,9})[ -](\d{4})(?:[ T]\d{2}:\d{2}(?::\d{2})?)?",
        value,
    )
    if match:
        month = MONTHS.get(match.group(2).casefold())
        if month is None:
            return None, "unparseable_date"
        return _valid_ymd(int(match.group(3)), month, int(match.group(1)))
    match = re.fullmatch(
        r"([A-Za-z]{3,9})[ -](\d{1,2}),?[ -](\d{4})(?:[ T]\d{2}:\d{2}(?::\d{2})?)?",
        value,
    )
    if match:
        month = MONTHS.get(match.group(1).casefold())
        if month is None:
            return None, "unparseable_date"
        return _valid_ymd(int(match.group(3)), month, int(match.group(2)))
    return None, "unparseable_date"


def _valid_ymd(year: int, month: int, day: int) -> tuple[str | None, str]:
    if year < 1900 or year > 2100:
        return None, "date_out_of_range"
    try:
        return datetime(year, month, day).date().isoformat(), ""
    except ValueError:
        return None, "unparseable_date"


def _parse_amount(value: str) -> tuple[str | None, str]:
    """Return a plain number, or a reason when the value is invalid or ambiguous.

    A single separator followed by exactly three digits, such as 1,200 or 1.200,
    is ambiguous. A second separator, a repeated thousands group, or a space
    between thousands groups fixes the reading.
    """
    negative = value.startswith("(") and value.endswith(")")
    inner = value[1:-1].strip() if negative else value
    if inner.endswith("-") and inner[:-1].strip():
        negative = True
        inner = inner[:-1].strip()
    inner = re.sub(r"[^0-9eE.,+\-\s]", "", inner.replace("\u00a0", " ")).strip()
    inner = re.sub(r"(?<!\d)[eE]|[eE](?![+-]?\d)", "", inner).strip()
    if re.fullmatch(r"[+-]?\d{1,3}(?: \d{3})+", inner):
        inner = inner.replace(" ", "")
    elif " " in inner:
        return None, "unparseable_amount"
    if inner in {"", "-", ".", "-.", "+", "+."}:
        return None, "unparseable_amount"
    try:
        if SCIENCE_RE.fullmatch(inner):
            number = Decimal(inner)
        else:
            normalized, failed = _normalize_separators(inner)
            if failed:
                return None, failed
            number = Decimal(normalized or "")
    except (ValueError, InvalidOperation):
        return None, "unparseable_amount"
    if negative:
        number = -abs(number)
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return (text if text not in {"", "-", "."} else "0"), ""


def _normalize_separators(value: str) -> tuple[str | None, str]:
    sign = ""
    if value.startswith(("+", "-")):
        sign, value = value[0], value[1:]
    if "," in value and "." in value:
        decimal = "," if value.rfind(",") > value.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        whole, separator, fraction = value.rpartition(decimal)
        groups = whole.split(thousands)
        if (
            not fraction.isdigit()
            or not groups
            or not groups[0].isdigit()
            or len(groups[0]) > 3
            or any(not group.isdigit() or len(group) != 3 for group in groups[1:])
        ):
            return None, "unparseable_amount"
        return sign + "".join(groups) + "." + fraction, ""
    separator = "," if "," in value else "." if "." in value else ""
    if not separator:
        return sign + value, ""
    if value.count(separator) > 1:
        if THOUSANDS_RE.fullmatch(value):
            return sign + value.replace(separator, ""), ""
        return None, "unparseable_amount"
    whole, fraction = value.split(separator)
    if not whole.isdigit() or not fraction.isdigit():
        return None, "unparseable_amount"
    if len(fraction) == 3 and len(whole) <= 3:
        return None, "ambiguous_amount"
    return sign + whole + "." + fraction, ""
