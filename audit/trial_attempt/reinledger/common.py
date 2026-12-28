"""Shared helpers for ReinLedger."""
import hashlib
import json

from . import ReinError


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj):
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def require_int(value, code, detail=""):
    if not is_int(value):
        raise ReinError(code, detail or "expected int")
    return value


def require_nonneg_int(value, code="AMOUNT_INVALID", detail=""):
    if not is_int(value) or value < 0:
        raise ReinError(code, detail or "expected non-negative int")
    return value


def require_amount(value, code="AMOUNT_INVALID", detail=""):
    return require_nonneg_int(value, code, detail)


def require_bps(value, code="SHARE_BPS_INVALID", detail=""):
    if not is_int(value) or value < 0 or value > 10000:
        raise ReinError(code, detail or "expected bps int in 0..10000")
    return value


def require_nonblank_str(value, code, detail=""):
    if not isinstance(value, str) or not value.strip():
        raise ReinError(code, detail or "expected non-blank string")
    return value
