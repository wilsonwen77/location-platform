#!/usr/bin/env python3
# PLATFORM-T02 contract verifier.
#
# Checks for base/safety OpenAPI, error catalog, event envelope, generator
# determinism, and dependency presence. All failures exit non-zero with a
# distinct code so the test harness can assert that a specific guard fires.
#
# Exit codes:
#   0  OK
#   10 BLOCKED_DEPENDENCY-PYYAML
#   11 BLOCKED_DEPENDENCY-JSONSCHEMA
#   12 BLOCKED_SOURCE (missing/mismatched upstream)
#   20 CONTRACT_INPUT_INVALID (file not parseable)
#   30 OPENAPI_REF_UNRESOLVED
#   31 OPENAPI_OPERATION_ID_DUPLICATE
#   32 OPENAPI_SECURITY_MISSING
#   33 OPENAPI_RESPONSE_ENVELOPE_MISSING
#   34 OPENAPI_ERROR_CODE_NOT_IN_CATALOG
#   40 CATALOG_CRITICAL_UNREFERENCED
#   41 CATALOG_CODE_UNKNOWN
#   50 EVENT_ENVELOPE_VALIDATION_FAIL
#   51 EVENT_ENVELOPE_SHOULD_REJECT
#   60 GENERATOR_DRIFT
#
from __future__ import annotations
import argparse
import filecmp
import io
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

# Windows cmd/PowerShell default stderr codepage mangles Chinese. Reconfigure
# to UTF-8 up-front so blocked-violation messages stay readable to tests and
# receipts; stdout stays writable even if reconfigure is unsupported.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass

SCRIPT = Path(__file__).resolve()
PLATFORM_ROOT = SCRIPT.parent.parent
PROJECT_ROOT = PLATFORM_ROOT.parent
CONTRACTS_DIR = PLATFORM_ROOT / "packages" / "contracts"
GENERATED_PY_DIR = PLATFORM_ROOT / "apps" / "api-host" / "src" / "api_host" / "generated"
GENERATED_TS_DIR = PLATFORM_ROOT / "packages" / "api-client-ts" / "src" / "generated"


class VerifyError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _import_yaml():
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise VerifyError(10, f"BLOCKED_DEPENDENCY-PYYAML: PyYAML 不可用（{exc}）；不得安裝新套件。")
    return yaml


def _import_jsonschema():
    try:
        import jsonschema  # type: ignore
    except ImportError as exc:
        raise VerifyError(11, f"BLOCKED_DEPENDENCY-JSONSCHEMA: jsonschema 不可用（{exc}）；不得安裝新套件。")
    return jsonschema


def load_yaml_file(path: Path):
    yaml = _import_yaml()
    try:
        with path.open("rb") as f:
            return yaml.safe_load(f)
    except Exception as exc:
        raise VerifyError(20, f"CONTRACT_INPUT_INVALID: 無法解析 YAML {path}（{exc}）。")


def load_json_file(path: Path):
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception as exc:
        raise VerifyError(20, f"CONTRACT_INPUT_INVALID: 無法解析 JSON {path}（{exc}）。")


# ---- OpenAPI ----

OPENAPI_ERROR_STATUSES = {"400", "401", "403", "404", "405", "409", "412", "413", "415", "422", "428", "429", "500", "503"}


def _collect_refs(obj, out):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "$ref" and isinstance(value, str):
                out.append(value)
            else:
                _collect_refs(value, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_refs(item, out)


def _resolve_ref(doc, ref):
    if not ref.startswith("#/"):
        return False  # external refs not permitted in this contract set
    node = doc
    for segment in ref[2:].split("/"):
        segment = segment.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and segment in node:
            node = node[segment]
        else:
            return False
    return True


def verify_openapi(path: Path, catalog: dict, kind: str) -> list[str]:
    doc = load_yaml_file(path)
    notes = [f"openapi:{kind} 已載入 {path.name}（paths={len(doc.get('paths') or {})}）"]
    if doc.get("openapi") != "3.1.0":
        raise VerifyError(20, f"CONTRACT_INPUT_INVALID: {path} 必須是 OpenAPI 3.1.0（實際={doc.get('openapi')!r}）。")

    # $ref resolution
    refs: list[str] = []
    _collect_refs(doc, refs)
    for ref in refs:
        if not _resolve_ref(doc, ref):
            raise VerifyError(30, f"OPENAPI_REF_UNRESOLVED: {path} 中 $ref {ref!r} 無法解析。")

    # operationId uniqueness
    operation_ids: set[str] = set()
    paths = doc.get("paths") or {}
    for path_key, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method in {"parameters", "summary", "description", "servers", "$ref"}:
                continue
            if not isinstance(operation, dict):
                continue
            op_id = operation.get("operationId")
            if not op_id:
                raise VerifyError(20, f"CONTRACT_INPUT_INVALID: {path} 中 {method.upper()} {path_key} 缺 operationId。")
            if op_id in operation_ids:
                raise VerifyError(31, f"OPENAPI_OPERATION_ID_DUPLICATE: 重複 operationId {op_id!r} 在 {path}。")
            operation_ids.add(op_id)

    # Protected routes have security; health* explicitly exempt.
    global_security_present = isinstance(doc.get("security"), list) and len(doc.get("security")) > 0
    for path_key, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method in {"parameters", "summary", "description", "servers", "$ref"}:
                continue
            if not isinstance(operation, dict):
                continue
            op_security = operation.get("security")
            if op_security is None:
                if not global_security_present:
                    raise VerifyError(32, f"OPENAPI_SECURITY_MISSING: {method.upper()} {path_key} 無任何 security（全域或 operation）。")
                continue
            # operation declared security explicitly
            if op_security == []:
                # Public endpoint; allowed only for /health*
                if not path_key.startswith("/health"):
                    raise VerifyError(32, f"OPENAPI_SECURITY_MISSING: {method.upper()} {path_key} 明確解除 security，但不是 /health*。")

    # Error responses use shared envelope component (Problem for base, ErrorEnvelope for safety)
    envelope_schema_names = {"base": "Problem", "safety": "ErrorEnvelope"}
    envelope_name = envelope_schema_names[kind]
    envelope_ref = f"#/components/schemas/{envelope_name}"
    for path_key, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if not isinstance(operation, dict):
                continue
            responses = operation.get("responses") or {}
            for status, response in responses.items():
                if status not in OPENAPI_ERROR_STATUSES:
                    continue
                target = response
                if isinstance(response, dict) and "$ref" in response:
                    # resolve one level
                    ref_path = response["$ref"]
                    if ref_path.startswith("#/components/responses/"):
                        name = ref_path.split("/")[-1]
                        target = (doc.get("components") or {}).get("responses", {}).get(name) or {}
                content = (target.get("content") if isinstance(target, dict) else None) or {}
                if not content:
                    continue  # inline response without body is tolerated
                references = []
                _collect_refs(content, references)
                if envelope_ref not in references:
                    raise VerifyError(
                        33,
                        f"OPENAPI_RESPONSE_ENVELOPE_MISSING: {method.upper()} {path_key} 回應 {status} 未引用共同 envelope {envelope_ref}。",
                    )

    # x-error-codes exist in catalog
    responses = (doc.get("components") or {}).get("responses") or {}
    for name, response in responses.items():
        if not isinstance(response, dict):
            continue
        codes = response.get("x-error-codes")
        if codes is None:
            continue
        if not isinstance(codes, list):
            raise VerifyError(20, f"CONTRACT_INPUT_INVALID: components.responses.{name}.x-error-codes 不是陣列。")
        for code in codes:
            if code not in catalog["codes"]:
                raise VerifyError(
                    34,
                    f"OPENAPI_ERROR_CODE_NOT_IN_CATALOG: {kind} 的 {name} 列出 x-error-codes {code!r}，catalog 無此碼。",
                )

    notes.append(f"openapi:{kind} 檢查通過（operations={len(operation_ids)}, refs={len(refs)}）")
    return notes


# ---- Error catalog ----

def verify_errors(catalog_path: Path, response_map_path: Path) -> list[str]:
    catalog = load_yaml_file(catalog_path)
    response_map = load_yaml_file(response_map_path)
    if not isinstance(catalog, dict) or "codes" not in catalog:
        raise VerifyError(20, "CONTRACT_INPUT_INVALID: catalog.yaml 缺 codes 區塊。")
    all_codes = set(catalog["codes"].keys())
    referenced = set()
    for scope, buckets in response_map.items():
        if scope == "schemaVersion":
            continue
        if not isinstance(buckets, dict):
            continue
        for bucket, codes in buckets.items():
            if not isinstance(codes, list):
                continue
            for code in codes:
                if code not in all_codes:
                    raise VerifyError(41, f"CATALOG_CODE_UNKNOWN: response-map {scope}.{bucket} 引用未知碼 {code!r}。")
                referenced.add(code)
    for code, meta in catalog["codes"].items():
        if meta.get("critical") and code not in referenced:
            raise VerifyError(40, f"CATALOG_CRITICAL_UNREFERENCED: 關鍵錯誤 {code!r} 未被 response-code-map 引用。")
    return [f"catalog 檢查通過（codes={len(all_codes)}, referenced={len(referenced)}）"]


# ---- Event envelope ----

def _format_checker(jsonschema):
    # jsonschema's draft 2020-12 ships a FormatChecker that recognizes date-time
    # and uuid when their optional dependencies are present. We rely on the
    # built-in defaults; missing format support is treated as unknown and
    # silently permitted, which keeps our mutation tests honest about which
    # fields they violate (we assert against the schema's own structural rules
    # too, so "yesterday" fails pattern/length even without format_checker).
    try:
        return jsonschema.Draft202012Validator.FORMAT_CHECKER  # type: ignore[attr-defined]
    except AttributeError:
        return jsonschema.FormatChecker()


def _try_validate(jsonschema, schema, sample, path_hint: str):
    checker = _format_checker(jsonschema)
    try:
        jsonschema.validate(instance=sample, schema=schema, format_checker=checker)
        return None
    except jsonschema.ValidationError as exc:
        return f"{path_hint}: {exc.message}"


def _default_valid_sample():
    # Shape aligned with construction-blueprint/03_模組邊界與施工依賴DAG.md: UUIDv7
    # event_id, UUID installation/tenant/site (any version), UUID aggregate_id,
    # RFC 3339 UTC-Z occurred_at.
    return {
        "event_id": "01926c7f-7ab9-7123-8abc-abcdef012345",
        "event_type": "asset.binding.created",
        "schema_version": 1,
        "installation_id": "22222222-2222-4222-8222-222222222222",
        "tenant_id": "33333333-3333-4333-8333-333333333333",
        "site_id": "44444444-4444-4444-8444-444444444444",
        "aggregate_type": "asset",
        "aggregate_id": "55555555-5555-4555-8555-555555555555",
        "aggregate_version": 1,
        "occurred_at": "2026-10-12T01:23:45Z",
        "trace_id": "trace-abcdef1234567890",
        "payload": {"example": True},
    }


def _default_valid_variants():
    """Positive samples beyond the vanilla default."""
    base = _default_valid_sample()
    return {
        "null-site_id": {**base, "site_id": None},
        "fractional-utc-time": {**base, "occurred_at": "2026-10-12T01:23:45.123456Z"},
    }


def _default_invalid_samples():
    base = _default_valid_sample
    return {
        "missing-event_id": {**base(), **{"event_id": None}},
        "missing-tenant_id": {k: v for k, v in base().items() if k != "tenant_id"},
        "missing-aggregate_version": {k: v for k, v in base().items() if k != "aggregate_version"},
        "bad-timestamp": {**base(), "occurred_at": "yesterday"},
        "non-utc-timestamp": {**base(), "occurred_at": "2026-10-12T01:23:45+08:00"},
        "non-uuidv7-event_id": {**base(), "event_id": "11111111-1111-4111-8111-111111111111"},
        "non-uuid-site_id": {**base(), "site_id": "not-a-uuid"},
        "non-uuid-aggregate_id": {**base(), "aggregate_id": "asset-abc-001"},
        "extra-property": {**base(), "foobar": "nope"},
    }


def verify_events(envelope_path: Path, sample_path: Path | None = None, should_reject: bool = False) -> list[str]:
    jsonschema = _import_jsonschema()
    schema = load_json_file(envelope_path)
    if sample_path is not None:
        samples: dict = {"custom": load_json_file(sample_path)}
        valid_names: set = {"custom"}
    else:
        samples = {"valid-default": _default_valid_sample()}
        valid_variants = _default_valid_variants()
        for key, value in valid_variants.items():
            samples[f"valid-{key}"] = value
        samples.update(_default_invalid_samples())
        valid_names = {name for name in samples if name == "valid-default" or name.startswith("valid-")}

    notes: list[str] = []
    for name, sample in samples.items():
        err = _try_validate(jsonschema, schema, sample, f"event:{name}")
        is_invalid = name not in valid_names
        if should_reject or is_invalid:
            if err is None:
                raise VerifyError(51, f"EVENT_ENVELOPE_SHOULD_REJECT: {name} 應被拒絕但通過。")
            notes.append(f"event:{name} 正確拒絕（{err}）")
        else:
            if err is not None:
                raise VerifyError(50, f"EVENT_ENVELOPE_VALIDATION_FAIL: {name} 應通過但失敗（{err}）。")
            notes.append(f"event:{name} 正確通過")
    return notes


# ---- Generator determinism ----

def verify_generator() -> list[str]:
    # Spawn generator in dry-run (writes to temp dir), diff against committed.
    import subprocess
    tmp = Path(tempfile.mkdtemp(prefix="t02-verify-")).resolve()
    try:
        result = subprocess.run(
            [sys.executable, str(PLATFORM_ROOT / "scripts" / "generate-contracts.py"), "--out-dir", str(tmp)],
            capture_output=True,
            text=True,
            cwd=str(PROJECT_ROOT),
        )
        if result.returncode != 0:
            raise VerifyError(60, f"GENERATOR_DRIFT: generator 執行失敗（{result.returncode}）：{result.stderr.strip()}")
        notes = []
        committed_root = PLATFORM_ROOT
        drift: list[str] = []
        for src in sorted(tmp.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(tmp)
            dst = committed_root / rel
            if not dst.exists():
                drift.append(f"missing committed file: {rel}")
                continue
            if dst.read_bytes() != src.read_bytes():
                drift.append(f"content drift: {rel}")
        if drift:
            raise VerifyError(60, "GENERATOR_DRIFT: " + "; ".join(drift))
        notes.append("generator byte-identical 複驗通過")
        return notes
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---- Dependency check ----

def verify_deps() -> list[str]:
    _import_yaml()
    _import_jsonschema()
    return ["依賴齊備：PyYAML, jsonschema"]


# ---- CLI ----

def run_mode(mode: str, args: argparse.Namespace) -> list[str]:
    results: list[str] = []
    if mode == "deps":
        return verify_deps()
    catalog_path = Path(args.catalog) if args.catalog else (CONTRACTS_DIR / "errors" / "catalog.yaml")
    response_map_path = Path(args.response_map) if args.response_map else (CONTRACTS_DIR / "response-code-map.yaml")
    base_path = Path(args.base) if args.base else (CONTRACTS_DIR / "openapi" / "base.yaml")
    safety_path = Path(args.safety) if args.safety else (CONTRACTS_DIR / "openapi" / "safety.yaml")
    envelope_path = Path(args.envelope) if args.envelope else (CONTRACTS_DIR / "events" / "envelope.schema.json")
    sample_path = Path(args.sample) if args.sample else None

    if mode in {"all", "openapi"}:
        catalog = load_yaml_file(catalog_path)
        results += verify_openapi(base_path, catalog, "base")
        results += verify_openapi(safety_path, catalog, "safety")
    if mode in {"all", "errors"}:
        results += verify_errors(catalog_path, response_map_path)
    if mode in {"all", "events"}:
        results += verify_events(envelope_path, sample_path, should_reject=args.expect_reject)
    if mode == "all":
        results += verify_generator()
    elif mode == "generator":
        results += verify_generator()
    return results


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="verify-contracts")
    parser.add_argument("mode", choices=["all", "openapi", "errors", "events", "generator", "deps"])
    parser.add_argument("--base", help="Alternate base OpenAPI path.")
    parser.add_argument("--safety", help="Alternate safety OpenAPI path.")
    parser.add_argument("--catalog", help="Alternate catalog path.")
    parser.add_argument("--response-map", help="Alternate response-code-map path.")
    parser.add_argument("--envelope", help="Alternate event envelope schema path.")
    parser.add_argument("--sample", help="Event sample JSON file to validate.")
    parser.add_argument("--expect-reject", action="store_true", help="Expect every sample to be rejected (negative test).")
    args = parser.parse_args(argv)

    try:
        results = run_mode(args.mode, args)
    except VerifyError as err:
        print(err.args[0], file=sys.stderr)
        return err.code
    for line in results:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
