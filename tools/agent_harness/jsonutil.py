"""Strict JSON loading shared by the verifier and the telemetry normalizer.

Differences from json.loads defaults: NaN/Infinity rejected, duplicate object
keys rejected, floats parsed as Decimal (never binary float), bounded exponent.
"""
import json
from decimal import Decimal, InvalidOperation

MAX_ABS_ADJUSTED_EXPONENT = 400


class InputError(Exception):
    """Input cannot be interpreted (maps to CLI exit code 2)."""


class JsonSyntaxError(InputError):
    """Plain JSON syntax error (possibly truncated text), as opposed to a rejected value."""


def _reject_constant(name):
    raise ValueError("non-finite number literal: %s" % name)


def _parse_float(text):
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("invalid number: %s" % text)
    if not value.is_finite() or abs(value.adjusted()) > MAX_ABS_ADJUSTED_EXPONENT:
        raise ValueError("number out of supported range: %s" % text[:40])
    return value


def _parse_int(text):
    if len(text) > 30:
        raise ValueError("integer literal too long")
    return int(text)


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key: %s" % key)
        result[key] = value
    return result


def loads(data):
    """Parse bytes or str into Python objects; raise InputError on any problem."""
    if isinstance(data, (bytes, bytearray)):
        try:
            data = bytes(data).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InputError("not valid UTF-8: %s" % exc)
    try:
        return json.loads(
            data,
            parse_float=_parse_float,
            parse_int=_parse_int,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicates,
        )
    except json.JSONDecodeError as exc:
        raise JsonSyntaxError("invalid JSON: %s" % exc)
    except (ValueError, RecursionError) as exc:
        raise InputError("invalid JSON: %s" % exc)


def is_int(value):
    return type(value) is int


def is_number(value):
    """True for a JSON number (int or Decimal); bool and str are not numbers."""
    return type(value) is int or isinstance(value, Decimal)


def to_decimal(value):
    return Decimal(value) if type(value) is int else value


def dec_str(value):
    """Canonical string for a Decimal without exponent notation."""
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"
