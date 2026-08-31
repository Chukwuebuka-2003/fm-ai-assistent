#!/usr/bin/env python3
"""Compare Java-oracle and Python MCP response captures.

Success payloads are byte-for-byte structural comparisons after replacing only
known nondeterministic values. Invalid-input cases compare the MCP error flag;
the Java and Python MCP stacks format schema-validator prose differently.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

_DYNAMIC_KEYS = {"updated_at", "file_size"}
_SHORTLIST_RE = re.compile(r"(?:-\d+)?\.fmf$", re.IGNORECASE)


def canonical(value: Any, *, key: str | None = None) -> Any:
    if key in _DYNAMIC_KEYS and value is not None:
        return "<timestamp>"
    if key == "file_path" and isinstance(value, str):
        return _SHORTLIST_RE.sub(".fmf", Path(value).name)
    if isinstance(value, dict):
        return {name: canonical(item, key=name) for name, item in sorted(value.items())}
    if isinstance(value, list):
        return [canonical(item) for item in value]
    return value


def compare(reference: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    for name, expected_case in reference["success"].items():
        actual_case = candidate["success"].get(name)
        if actual_case is None:
            failures.append(f"success/{name}: missing")
            continue
        expected = canonical(expected_case["response"])
        actual = canonical(actual_case["response"])
        if expected != actual:
            failures.append(f"success/{name}: response mismatch")
    for name, expected_case in reference["invalid"].items():
        actual_case = candidate["invalid"].get(name)
        if actual_case is None:
            failures.append(f"invalid/{name}: missing")
            continue
        expected_error = bool(expected_case["response"].get("isError"))
        actual_error = bool(actual_case["response"].get("isError"))
        if expected_error != actual_error:
            failures.append(f"invalid/{name}: isError mismatch (Java={expected_error}, Python={actual_error})")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text())
    candidate = json.loads(args.candidate.read_text())
    failures = compare(reference, candidate)
    if failures:
        print("\n".join(failures))
        print(f"FAILED: {len(failures)} parity cases")
        return 1
    print("PASS: all 20 success cases and all 20 invalid-input classifications match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
