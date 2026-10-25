#!/usr/bin/env python3
"""Generate a deterministic, site-scoped CRUD module from a validated JSON spec."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

IDENT = re.compile(r"^[a-z][a-z0-9_]*$")
ENTITY = re.compile(r"^[A-Z][A-Za-z0-9]*$")
CAPABILITY = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){2,4}$")
TYPE_MAP = {"string": "str", "integer": "int", "uuid": "str"}
FIELD_KEYS = {"name", "type", "create", "mutable", "min_length", "max_length", "minimum", "maximum", "enum"}
REQUIRED_KEYS = {"module", "entity", "table", "scope_field", "code_field", "fields", "capabilities"}


def fail(message: str) -> "None":
    print("INVALID_SPEC: " + message, file=sys.stderr)
    raise SystemExit(20)


def load_spec(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        fail("cannot parse JSON: %s" % exc)
    if not isinstance(data, dict) or set(data) != REQUIRED_KEYS:
        fail("top-level keys must exactly match %s" % sorted(REQUIRED_KEYS))
    for key in ("module", "table", "scope_field", "code_field"):
        if not isinstance(data[key], str) or not IDENT.fullmatch(data[key]):
            fail("%s is not a safe identifier" % key)
    if not isinstance(data["entity"], str) or not ENTITY.fullmatch(data["entity"]):
        fail("entity is invalid")
    caps = data["capabilities"]
    if not isinstance(caps, dict) or set(caps) != {"read", "manage"}:
        fail("capabilities must contain read/manage")
    if any(not isinstance(v, str) or not CAPABILITY.fullmatch(v) for v in caps.values()):
        fail("capability code is invalid")
    fields = data["fields"]
    if not isinstance(fields, list) or not fields:
        fail("fields must be a non-empty list")
    names = []
    for item in fields:
        if not isinstance(item, dict) or not {"name", "type", "create", "mutable"}.issubset(item) or set(item) - FIELD_KEYS:
            fail("each field needs name/type/create/mutable and only supported constraints")
        if not isinstance(item["name"], str) or not IDENT.fullmatch(item["name"]):
            fail("unsafe field identifier")
        if item["type"] not in TYPE_MAP or type(item["create"]) is not bool or type(item["mutable"]) is not bool:
            fail("invalid field type/flags")
        if item.get("min_length") is not None and (item["type"] != "string" or type(item["min_length"]) is not int or item["min_length"] < 0):
            fail("min_length only supports non-negative string constraint")
        if item.get("max_length") is not None and (item["type"] != "string" or type(item["max_length"]) is not int or item["max_length"] < 1):
            fail("max_length only supports positive string constraint")
        if item.get("minimum") is not None and (item["type"] != "integer" or type(item["minimum"]) is not int):
            fail("minimum only supports integer constraint")
        if item.get("maximum") is not None and (item["type"] != "integer" or type(item["maximum"]) is not int):
            fail("maximum only supports integer constraint")
        if "enum" in item and (not isinstance(item["enum"], list) or not item["enum"] or any(not isinstance(v, str) for v in item["enum"])):
            fail("enum must be a non-empty string list")
        names.append(item["name"])
    if len(names) != len(set(names)):
        fail("duplicate fields")
    for required in ("id", data["scope_field"], data["code_field"], "row_version"):
        if required not in names:
            fail("missing required field %s" % required)
    if data["scope_field"] not in [f["name"] for f in fields if f["create"]]:
        fail("scope field must be supplied on create")
    return data


def render_domain(spec: dict) -> str:
    entity = spec["entity"]
    declarations = "\n".join("    %s: %s" % (f["name"], TYPE_MAP[f["type"]]) for f in spec["fields"])
    projection = "\n".join('            "%s": self.%s,' % (f["name"], f["name"]) for f in spec["fields"])
    create = tuple(f["name"] for f in spec["fields"] if f["create"])
    mutable = tuple(f["name"] for f in spec["fields"] if f["mutable"])
    constraints = {f["name"]: {k: v for k, v in f.items() if k not in {"name", "create", "mutable"}} for f in spec["fields"]}
    return f'''"""Generated standard resource domain. Edit the JSON spec and regenerate."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Dict

CREATE_FIELDS = {create!r}
MUTABLE_FIELDS = {mutable!r}
FIELD_CONSTRAINTS = {constraints!r}

class ValidationError(Exception): pass
class NotFound(Exception): pass
class ScopeDenied(Exception): pass
class VersionConflict(Exception): pass
class CodeConflict(Exception): pass
class PermissionDenied(Exception): pass

@dataclass(frozen=True)
class {entity}:
{declarations}

    def to_contract(self) -> Dict[str, Any]:
        return {{
{projection}
        }}

def _validate_value(name: str, value: Any) -> Any:
    rule = FIELD_CONSTRAINTS[name]
    kind = rule["type"]
    if kind == "uuid":
        if not isinstance(value, str): raise ValidationError(name + " must be UUID")
        try: uuid.UUID(value)
        except (ValueError, TypeError, AttributeError) as exc: raise ValidationError(name + " must be UUID") from exc
    elif kind == "string":
        if not isinstance(value, str): raise ValidationError(name + " must be string")
        if len(value) < rule.get("min_length", 0): raise ValidationError(name + " is too short")
        if rule.get("max_length") is not None and len(value) > rule["max_length"]: raise ValidationError(name + " is too long")
        if rule.get("enum") is not None and value not in rule["enum"]: raise ValidationError(name + " is outside enum")
    elif kind == "integer":
        if type(value) is not int: raise ValidationError(name + " must be integer")
        if rule.get("minimum") is not None and value < rule["minimum"]: raise ValidationError(name + " is too small")
        if rule.get("maximum") is not None and value > rule["maximum"]: raise ValidationError(name + " is too large")
    return value

def validate_payload(body: Any, allowed: tuple[str, ...], *, require_all: bool) -> Dict[str, Any]:
    if not isinstance(body, dict): raise ValidationError("body must be an object")
    if set(body) - set(allowed): raise ValidationError("unknown fields")
    if require_all and set(allowed) - set(body): raise ValidationError("missing fields")
    if not body: raise ValidationError("empty body")
    return {{name: _validate_value(name, value) for name, value in body.items()}}

def parse_if_match(value: Any) -> int:
    if not isinstance(value, str) or not re.fullmatch(r'"?[1-9][0-9]*"?', value):
        raise VersionConflict("If-Match must contain a positive row version")
    return int(value.strip('"'))
'''


def render_ports(spec: dict) -> str:
    entity = spec["entity"]
    return f'''"""Generated repository port."""
from typing import Dict, List, Optional, Protocol, Tuple
from .domain import {entity}

class Repository(Protocol):
    def site_in_scope(self, site_id: str) -> bool: ...
    def list_items(self, site_id: str, status: Optional[str]) -> List[{entity}]: ...
    def create_item(self, values: Dict[str, object]) -> {entity}: ...
    def update_item(self, item_id: str, site_id: str, expected_version: int,
                    changes: Dict[str, object]) -> Tuple[str, Optional[{entity}]]: ...
'''


def render_application(spec: dict) -> str:
    scope = spec["scope_field"]
    return f'''"""Generated standard CRUD use cases."""
from .domain import (CREATE_FIELDS, MUTABLE_FIELDS, NotFound, ScopeDenied,
                     VersionConflict, validate_payload)

def list_items(repo, site_id, status=None):
    if not repo.site_in_scope(site_id): raise ScopeDenied()
    return {{"items": [x.to_contract() for x in repo.list_items(site_id, status)]}}

def create_item(repo, body):
    values = validate_payload(body, CREATE_FIELDS, require_all=True)
    if not repo.site_in_scope(values["{scope}"]): raise ScopeDenied()
    return repo.create_item(values)

def update_item(repo, item_id, site_id, expected_version, body):
    if not repo.site_in_scope(site_id): raise ScopeDenied()
    changes = validate_payload(body, MUTABLE_FIELDS, require_all=False)
    outcome, item = repo.update_item(item_id, site_id, expected_version, changes)
    if outcome == "not_found": raise NotFound()
    if outcome == "version_conflict": raise VersionConflict()
    return item
'''


def _row_constructor(spec: dict) -> str:
    return ", ".join("%s=str(row.%s)" % (f["name"], f["name"]) if f["type"] == "uuid" else "%s=row.%s" % (f["name"], f["name"]) for f in spec["fields"])


def render_sql(spec: dict) -> str:
    fields = spec["fields"]
    columns = ", ".join(f["name"] for f in fields)
    create_fields = [f["name"] for f in fields if f["create"]]
    mutable_fields = [f["name"] for f in fields if f["mutable"]]
    insert_columns = ", ".join(["installation_id", "tenant_id", *create_fields])
    insert_values = ", ".join(["app.current_installation()", "app.current_tenant()", *(":" + x for x in create_fields)])
    setters = {name: name + " = :" + name for name in mutable_fields}
    entity = spec["entity"]
    return f'''"""Generated SQL adapter; SQL identifiers were allow-listed by the generator."""
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError

from ..domain import CodeConflict, ScopeDenied, ValidationError, {entity}

TABLE = "{spec['table']}"
COLUMNS = "{columns}"
MUTABLE_SETTERS = {setters!r}

def _to_entity(row):
    return {entity}({_row_constructor(spec)})

class SqlRepository:
    def __init__(self, conn): self.conn = conn

    def site_in_scope(self, site_id):
        return bool(self.conn.execute(text("SELECT EXISTS(SELECT 1 FROM sites WHERE id=CAST(:sid AS uuid) AND (app.current_site_ids() IS NULL OR id=ANY(app.current_site_ids())))"), {{"sid": site_id}}).scalar())

    def list_items(self, site_id, status=None):
        sql = "SELECT " + COLUMNS + " FROM " + TABLE + " WHERE {spec['scope_field']}=CAST(:sid AS uuid)"
        params = {{"sid": site_id}}
        if status is not None: sql += " AND status=:status"; params["status"] = status
        rows = self.conn.execute(text(sql + " ORDER BY {spec['code_field']}"), params).fetchall()
        return [_to_entity(row) for row in rows]

    def create_item(self, values):
        try:
            row = self.conn.execute(text("INSERT INTO " + TABLE + " ({insert_columns}) VALUES ({insert_values}) RETURNING " + COLUMNS), values).one()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23505": raise CodeConflict() from exc
            if getattr(exc.orig, "sqlstate", None) == "23503": raise ScopeDenied() from exc
            raise
        except DataError as exc: raise ValidationError("database rejected value") from exc
        return _to_entity(row)

    def update_item(self, item_id, site_id, expected_version, changes):
        set_sql = ", ".join(MUTABLE_SETTERS[name] for name in changes)
        params = dict(changes, item_id=item_id, site_id=site_id, expected_version=expected_version)
        try:
            row = self.conn.execute(text("UPDATE " + TABLE + " SET " + set_sql + ", row_version=row_version+1, updated_at=now() WHERE id=CAST(:item_id AS uuid) AND {spec['scope_field']}=CAST(:site_id AS uuid) AND row_version=:expected_version RETURNING " + COLUMNS), params).fetchone()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23505": raise CodeConflict() from exc
            raise
        except DataError as exc: raise ValidationError("database rejected value") from exc
        if row is not None: return "updated", _to_entity(row)
        exists = self.conn.execute(text("SELECT EXISTS(SELECT 1 FROM " + TABLE + " WHERE id=CAST(:item_id AS uuid) AND {spec['scope_field']}=CAST(:site_id AS uuid))"), {{"item_id": item_id, "site_id": site_id}}).scalar()
        return ("version_conflict", None) if exists else ("not_found", None)
'''


def render_routes(spec: dict) -> str:
    module = spec["module"]
    read_cap = spec["capabilities"]["read"]
    manage_cap = spec["capabilities"]["manage"]
    scope = spec["scope_field"]
    return f'''"""Generated FastAPI routes. Mount explicitly from api_host startup."""
from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.authorization.application import require_capability
from modules.authorization.adapters.sql import SqlCapabilityRepository
from modules.identity.application import VerifiedPrincipal
from modules.{module} import application
from modules.{module}.adapters.sql import SqlRepository
from modules.{module}.domain import (CodeConflict, NotFound, PermissionDenied,
                                     ScopeDenied, ValidationError, VersionConflict,
                                     parse_if_match)

def _problem(status, code, detail=""):
    body = {{"type": "about:blank", "title": code, "status": status,
            "code": code, "trace_id": security.new_trace_id()}}
    if detail: body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")

def _mapped(exc):
    if isinstance(exc, PermissionDenied): return _problem(403, "PERMISSION_DENIED")
    if isinstance(exc, ScopeDenied): return _problem(403, "SITE_SCOPE_DENIED")
    if isinstance(exc, NotFound): return _problem(404, "NOT_FOUND")
    if isinstance(exc, VersionConflict): return _problem(428, "AGGREGATE_VERSION_CONFLICT")
    if isinstance(exc, CodeConflict): return _problem(409, "{spec['entity'].upper()}_CODE_CONFLICT")
    if isinstance(exc, ValidationError): return _problem(400, "VALIDATION_FAILED", str(exc))
    return None

def register_routes(app, require_principal):
    @app.get("/v1/{module}")
    def list_route({scope}: str = Query(...), status: str | None = Query(None), principal: VerifiedPrincipal = Depends(require_principal)):
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id, capability_code="{read_cap}", site_id={scope})
                return application.list_items(SqlRepository(conn), {scope}, status)
        except Exception as exc:
            result = _mapped(exc)
            if result is None: raise
            return result

    @app.post("/v1/{module}", status_code=201)
    async def create_route(request: Request, principal: VerifiedPrincipal = Depends(require_principal)):
        try: body = await request.json()
        except Exception: return _problem(400, "VALIDATION_FAILED", "request body is not valid JSON")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id, capability_code="{manage_cap}", site_id=body.get("{scope}") if isinstance(body, dict) else None)
                item = application.create_item(SqlRepository(conn), body)
                return item.to_contract()
        except Exception as exc:
            result = _mapped(exc)
            if result is None: raise
            return result

    @app.patch("/v1/{module}/{{item_id}}")
    async def update_route(item_id: str, request: Request, {scope}: str = Query(...), principal: VerifiedPrincipal = Depends(require_principal)):
        try:
            version = parse_if_match(request.headers.get("If-Match"))
            body = await request.json()
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id, capability_code="{manage_cap}", site_id={scope})
                item = application.update_item(SqlRepository(conn), item_id, {scope}, version, body)
                return item.to_contract()
        except Exception as exc:
            result = _mapped(exc)
            if result is None: raise
            return result
'''


def render_contract(spec: dict) -> str:
    def prop(field: dict, indent: str) -> str:
        yaml_type = {"string": "string", "uuid": "string", "integer": "integer"}[field["type"]]
        parts = ["type: " + yaml_type]
        if field["type"] == "uuid": parts.append("format: uuid")
        for json_name, yaml_name in (("min_length", "minLength"), ("max_length", "maxLength"),
                                     ("minimum", "minimum"), ("maximum", "maximum")):
            if json_name in field: parts.append("%s: %s" % (yaml_name, field[json_name]))
        if "enum" in field: parts.append("enum: [%s]" % ", ".join(field["enum"]))
        return "%s%s: {%s}" % (indent, field["name"], ", ".join(parts))

    fields = spec["fields"]
    create = [f for f in fields if f["create"]]
    mutable = [f for f in fields if f["mutable"]]
    entity = spec["entity"]
    return """components:
  schemas:
    {entity}:
      type: object
      additionalProperties: false
      required: [{all_names}]
      properties:
{all_props}
    Create{entity}Request:
      type: object
      additionalProperties: false
      required: [{create_names}]
      properties:
{create_props}
    Update{entity}Request:
      type: object
      additionalProperties: false
      minProperties: 1
      properties:
{mutable_props}
""".format(
        entity=entity,
        all_names=", ".join(f["name"] for f in fields),
        create_names=", ".join(f["name"] for f in create),
        all_props="\n".join(prop(f, "        ") for f in fields),
        create_props="\n".join(prop(f, "        ") for f in create),
        mutable_props="\n".join(prop(f, "        ") for f in mutable),
    )


def render_test(spec: dict) -> str:
    return f'''#!/usr/bin/env python3
"""Generated smoke test for {spec['entity']}."""
from domain import CREATE_FIELDS, MUTABLE_FIELDS
assert CREATE_FIELDS
assert MUTABLE_FIELDS
print("GENERATED_RESOURCE_TEST=PASS")
'''


def generate(spec: dict, out: Path) -> None:
    outputs = {
        "domain.py": render_domain(spec),
        "ports.py": render_ports(spec),
        "application.py": render_application(spec),
        "adapters/sql.py": render_sql(spec),
        "routes.py": render_routes(spec),
        "contract_fragment.yaml": render_contract(spec),
        "route_checklist.md": "# Route checklist\n\n- bearer token required\n- read capability: `%s`\n- write capability: `%s`\n- tenant_id never comes from request\n- no DELETE; change status to inactive\n" % (spec["capabilities"]["read"], spec["capabilities"]["manage"]),
        "test_resource.py": render_test(spec),
    }
    for rel, content in outputs.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.rstrip() + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    generate(load_spec(Path(args.spec)), Path(args.out_dir))
    print("SCAFFOLD_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
