#!/usr/bin/env python3
"""Run the synthetic interface examples without contacting any external service."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Validate the installed Skill against its synthetic examples.")
    parser.add_argument("--out", help="Optional directory for outputs and self-check.json; default is a temporary directory")
    parser.add_argument("--example", action="append", help="Run only this example name; repeatable")
    args = parser.parse_args()
    available = sorted(path.parent.name for path in (ROOT / "examples").glob("*/case.json"))
    selected = args.example or available
    unknown = sorted(set(selected) - set(available))
    if unknown:
        raise SystemExit(f"Unknown examples: {unknown}; available={available}")
    temporary = None
    if args.out:
        output_root = Path(args.out).resolve()
        output_root.mkdir(parents=True, exist_ok=True)
    else:
        temporary = tempfile.TemporaryDirectory(prefix="source-bound-self-check-")
        output_root = Path(temporary.name)
    records = []
    try:
        for name in selected:
            example = ROOT / "examples" / name
            output = output_root / name
            command = [sys.executable, str(ROOT / "run.py"), "--case", str(example / "case.json"), "--out", str(output), "--graph", str(example / "graph.json"), "--task", str(example / "task.md")]
            try:
                proc = subprocess.run(command, capture_output=True, text=True, timeout=240)
                result = json.loads((output / "result.json").read_text(encoding="utf-8"))
                failed = [item for item in result.get("verification", []) if item.get("result") == "fail"]
                record = {"example": name, "case_status": result.get("case_status"), "return_code": proc.returncode, "failed_checks": failed, "artifact": result.get("artifact")}
                record["pass"] = proc.returncode == 0 and result.get("case_status") == "complete" and not failed
            except Exception as exc:
                record = {"example": name, "pass": False, "error": f"{type(exc).__name__}: {exc}"}
            records.append(record)
            print(json.dumps(record, ensure_ascii=False))
        report = {"synthetic_examples_only": True, "external_api_calls": False, "results": records, "status": "PASS" if all(item.get("pass") for item in records) else "FAIL"}
        (output_root / "self-check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        summary = {"status": report["status"], "examples": len(records)}
        if args.out:
            summary["report"] = str(output_root / "self-check.json")
        else:
            summary["note"] = "Temporary outputs were removed; pass --out DIR to retain artifacts and self-check.json."
        print(json.dumps(summary, ensure_ascii=False))
        return 0 if report["status"] == "PASS" else 1
    finally:
        if temporary is not None:
            temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
