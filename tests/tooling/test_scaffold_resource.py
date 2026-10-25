#!/usr/bin/env python3
"""Standard resource scaffold generator behavior and fail-closed checks."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "scaffold-resource.py"
SPEC = ROOT / "resource-specs" / "buildings.json"
REQUIRED = {
    "domain.py", "ports.py", "application.py", "adapters/sql.py",
    "contract_fragment.yaml", "routes.py", "route_checklist.md", "test_resource.py",
}
results = []


def record(name, ok, detail=""):
    results.append((name, ok))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, " :: " + detail if detail else ""))


record("generator exists", SCRIPT.is_file())
record("building resource spec exists", SPEC.is_file())

if SCRIPT.is_file() and SPEC.is_file():
    with tempfile.TemporaryDirectory(prefix="resource-scaffold-") as tmp:
        out1 = Path(tmp) / "one"
        out2 = Path(tmp) / "two"
        r1 = subprocess.run([sys.executable, str(SCRIPT), "--spec", str(SPEC), "--out-dir", str(out1)],
                            text=True, capture_output=True)
        r2 = subprocess.run([sys.executable, str(SCRIPT), "--spec", str(SPEC), "--out-dir", str(out2)],
                            text=True, capture_output=True)
        files1 = {str(p.relative_to(out1)).replace("\\", "/") for p in out1.rglob("*") if p.is_file()}
        record("valid spec generates bundle", r1.returncode == 0 and files1 == REQUIRED,
               "exit=%s files=%s" % (r1.returncode, sorted(files1)))
        compile_targets = [str(p) for p in out1.rglob("*.py")]
        compiled = subprocess.run([sys.executable, "-m", "py_compile", *compile_targets],
                                  text=True, capture_output=True)
        record("all generated Python compiles", compiled.returncode == 0, compiled.stderr[-200:])
        sql_text = (out1 / "adapters" / "sql.py").read_text(encoding="utf-8")
        app_text = (out1 / "application.py").read_text(encoding="utf-8")
        routes_text = (out1 / "routes.py").read_text(encoding="utf-8")
        contract_text = (out1 / "contract_fragment.yaml").read_text(encoding="utf-8")
        record("generated CRUD is complete",
               all(token in sql_text for token in ("def list_items", "def create_item", "def update_item"))
               and all(token in app_text for token in ("def list_items", "def create_item", "def update_item"))
               and all(token in routes_text for token in ("@app.get", "@app.post", "@app.patch", "require_capability")))
        record("generated update binds target to site scope",
               "site_id=CAST(:site_id AS uuid)" in sql_text
               and "repo.update_item(item_id, site_id, expected_version, changes)" in app_text
               and "item_id, site_id, version, body" in routes_text)
        record("generated contract includes response/create/update schemas",
               all(name in contract_text for name in (
                   "Building:", "CreateBuildingRequest:", "UpdateBuildingRequest:")))
        # py_compile 只對第一份輸出產生 __pycache__；可重現性應只比較正式交付檔。
        digest1 = hashlib.sha256(b"".join((out1 / rel).read_bytes() for rel in sorted(REQUIRED))).hexdigest()
        digest2 = hashlib.sha256(b"".join((out2 / rel).read_bytes() for rel in sorted(REQUIRED))).hexdigest()
        record("generation deterministic", r2.returncode == 0 and digest1 == digest2)

        bad = Path(tmp) / "bad.json"
        data = json.loads(SPEC.read_text(encoding="utf-8"))
        data["table"] = "buildings; DROP TABLE tenants"
        bad.write_text(json.dumps(data), encoding="utf-8")
        rb = subprocess.run([sys.executable, str(SCRIPT), "--spec", str(bad),
                             "--out-dir", str(Path(tmp) / "bad-out")],
                            text=True, capture_output=True)
        record("unsafe SQL identifier blocked", rb.returncode != 0 and "INVALID_SPEC" in rb.stderr,
               "exit=%s" % rb.returncode)

passed = sum(1 for _, ok in results if ok)
failed = len(results) - passed
print("SCAFFOLD_RESULT=%d/%d PASS failed=%d" % (passed, len(results), failed))
raise SystemExit(1 if failed else 0)
