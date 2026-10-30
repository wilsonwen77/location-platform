"""PostgreSQL 角色範本與不可變角色修訂儲存。所有租戶表由 request_context 的 RLS 保護。"""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..role_domain import IdempotencyConflict, InvalidTransition, VersionConflict


def _row(row) -> dict | None:
    if row is None:
        return None
    value = dict(row._mapping)
    for key in ("id", "tenant_id", "proposed_by", "approved_by"):
        if value.get(key) is not None:
            value[key] = str(value[key])
    if isinstance(value.get("scope"), str):
        value["scope"] = json.loads(value["scope"])
    value["capabilities"] = list(value.get("capabilities") or [])
    return value


class SqlRoleRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def _audit(self, action: str, resource_type: str, resource_id: str,
               actor_id: str, digest_source: str, detail: dict) -> None:
        digest = hashlib.sha256((action + ":" + resource_id + ":" + digest_source).encode()).hexdigest()
        self._conn.execute(text(
            "INSERT INTO audit_log (installation_id,tenant_id,actor_id,action,resource_type,resource_id,entry_hash,masked_detail) "
            "VALUES (app.current_installation(),app.current_tenant(),CAST(:actor AS uuid),:action,"
            ":rtype,:rid,:digest,CAST(:detail AS jsonb))"
        ), {"actor": actor_id, "action": action, "rtype": resource_type, "rid": resource_id,
             "digest": digest, "detail": json.dumps(detail, ensure_ascii=False)})

    def has_capability(self, principal_id: str, capability_code: str,
                       site_id: str | None) -> bool:
        return bool(self._conn.execute(text(
            "SELECT EXISTS (SELECT 1 FROM role_assignments ra "
            "JOIN tenant_roles tr ON tr.tenant_id=ra.tenant_id AND tr.id=ra.role_id "
            "JOIN role_capability_grants g ON g.tenant_id=tr.tenant_id AND g.role_id=tr.id "
            "JOIN permission_capabilities pc ON pc.code=g.capability_code "
            "WHERE ra.principal_id=CAST(:principal AS uuid) AND ra.status='active' "
            "AND tr.status='active' AND pc.status='active' AND g.capability_code=:capability "
            "AND ra.valid_from<=now() AND (ra.valid_until IS NULL OR ra.valid_until>now()) "
            "AND (ra.site_id IS NULL OR ra.site_id=CAST(:site AS uuid)))"
        ), {"principal": principal_id, "capability": capability_code, "site": site_id}).scalar())

    def roles_for_principal(self, principal_id: str, site_ids: list | None = None) -> list[str]:
        """回該 principal 於當前 tenant（RLS）之有效 active 角色 code（排序去重）。供 /v1/me 回 roles。

        有效＝ra.status=active ＋ tr.status=active ＋ valid_from<=now ＋（valid_until 空或未來）；過期/撤銷/停用不計。
        site scope：tenant-wide 指派（ra.site_id IS NULL）恆計；site-scoped 指派僅當 ra.site_id ∈ 當前情境 site_ids。
        site_ids 為 None/空＝不納入 site-scoped（只 tenant-wide），避免未知情境誤授。RLS 已隔離 tenant。
        """
        from sqlalchemy import bindparam
        sids = [s for s in (site_ids or []) if s]
        rows = self._conn.execute(
            text(
                "SELECT DISTINCT tr.code FROM role_assignments ra "
                "JOIN tenant_roles tr ON tr.tenant_id=ra.tenant_id AND tr.id=ra.role_id "
                "WHERE ra.principal_id=CAST(:principal AS uuid) AND ra.status='active' AND tr.status='active' "
                "AND ra.valid_from<=now() AND (ra.valid_until IS NULL OR ra.valid_until>now()) "
                "AND (ra.site_id IS NULL OR ra.site_id = ANY(CAST(:sids AS uuid[])))"
            ).bindparams(bindparam("sids")),
            {"principal": principal_id, "sids": sids},
        ).scalars()
        return sorted(set(rows))

    def capabilities_for_principal(self, principal_id: str, site_id: str | None) -> set[str]:
        rows = self._conn.execute(text(
            "SELECT DISTINCT g.capability_code FROM role_assignments ra "
            "JOIN tenant_roles tr ON tr.tenant_id=ra.tenant_id AND tr.id=ra.role_id "
            "JOIN role_capability_grants g ON g.tenant_id=tr.tenant_id AND g.role_id=tr.id "
            "JOIN permission_capabilities pc ON pc.code=g.capability_code "
            "WHERE ra.principal_id=CAST(:principal AS uuid) AND ra.status='active' "
            "AND tr.status='active' AND pc.status='active' "
            "AND ra.valid_from<=now() AND (ra.valid_until IS NULL OR ra.valid_until>now()) "
            "AND (ra.site_id IS NULL OR ra.site_id=CAST(:site AS uuid))"
        ), {"principal": principal_id, "site": site_id}).scalars()
        return set(rows)

    def list_templates(self) -> list[dict]:
        rows = self._conn.execute(text(
            "SELECT t.code,t.version,t.name,t.plain_description,t.limitations,"
            "COALESCE(array_agg(c.capability_code ORDER BY c.capability_code) "
            "FILTER (WHERE c.capability_code IS NOT NULL), ARRAY[]::varchar[]) capabilities "
            "FROM role_template_versions t LEFT JOIN role_template_capabilities c "
            "ON c.template_code=t.code AND c.template_version=t.version "
            "WHERE t.status='active' AND NOT EXISTS ("
            " SELECT 1 FROM role_template_versions newer"
            " WHERE newer.code=t.code AND newer.status='active' AND newer.version>t.version) "
            "GROUP BY t.code,t.version,t.name,t.plain_description,t.limitations "
            "ORDER BY t.code"
        )).all()
        return [{"code": r.code, "version": r.version, "name": r.name,
                 "plain_description": r.plain_description,
                 "limitations": list(r.limitations), "capabilities": list(r.capabilities)} for r in rows]

    def _revision(self, where: str, params: dict) -> dict | None:
        row = self._conn.execute(text(
            "SELECT r.id,r.tenant_id,r.role_code,r.template_code,r.template_version,r.reason,"
            "r.scope,r.status,r.content_hash,r.request_hash,r.row_version,r.proposed_by,r.approved_by,"
            "COALESCE(array_agg(c.capability_code ORDER BY c.capability_code) "
            "FILTER (WHERE c.capability_code IS NOT NULL), ARRAY[]::varchar[]) capabilities "
            "FROM tenant_role_revisions r LEFT JOIN tenant_role_revision_capabilities c "
            "ON c.tenant_id=r.tenant_id AND c.revision_id=r.id WHERE " + where + " "
            "GROUP BY r.id"
        ), params).first()
        return _row(row)

    def create_revision(self, values: dict, idempotency_key: str, request_hash: str) -> dict:
        existing = self._revision("r.idempotency_key=:key", {"key": idempotency_key})
        if existing is not None:
            if existing["request_hash"] != request_hash:
                raise IdempotencyConflict("同一 Idempotency-Key 的內容不同")
            return existing
        rid = self._conn.execute(text(
            "INSERT INTO tenant_role_revisions "
            "(installation_id,tenant_id,role_code,template_code,template_version,reason,scope,"
            "content_hash,idempotency_key,request_hash,proposed_by) VALUES "
            "(app.current_installation(),app.current_tenant(),:role_code,:template_code,:template_version,"
            ":reason,CAST(:scope AS jsonb),:content_hash,:key,:request_hash,CAST(:actor AS uuid)) RETURNING id"
        ), {**values, "scope": json.dumps(values["scope"], ensure_ascii=False),
             "key": idempotency_key, "request_hash": request_hash,
             "actor": values["actor_id"]}).scalar_one()
        for capability in values["capabilities"]:
            self._conn.execute(text(
                "INSERT INTO tenant_role_revision_capabilities "
                "(installation_id,tenant_id,revision_id,capability_code) VALUES "
                "(app.current_installation(),app.current_tenant(),:rid,:capability)"
            ), {"rid": rid, "capability": capability})
        self._audit("authorization.role.propose", "tenant_role_revision", str(rid),
                    values["actor_id"], request_hash, {"role_code": values["role_code"]})
        return self.get_revision(str(rid))

    def get_revision(self, revision_id: str) -> dict | None:
        return self._revision("r.id=CAST(:id AS uuid)", {"id": revision_id})

    def active_capabilities(self, role_code: str) -> set[str]:
        return set(self._conn.execute(text(
            "SELECT g.capability_code FROM tenant_roles r JOIN role_capability_grants g "
            "ON g.tenant_id=r.tenant_id AND g.role_id=r.id "
            "WHERE r.code=:code AND r.status='active'"
        ), {"code": role_code}).scalars())

    def affected_users(self, role_code: str) -> int:
        return int(self._conn.execute(text(
            "SELECT count(DISTINCT a.principal_id) FROM tenant_roles r JOIN role_assignments a "
            "ON a.tenant_id=r.tenant_id AND a.role_id=r.id "
            "WHERE r.code=:code AND a.status='active'"
        ), {"code": role_code}).scalar() or 0)

    def save_preview(self, revision_id: str, status: str) -> dict:
        self._conn.execute(text(
            "UPDATE tenant_role_revisions SET status=:status,row_version=row_version+1,updated_at=now() "
            "WHERE id=CAST(:id AS uuid)"
        ), {"id": revision_id, "status": status})
        return self.get_revision(revision_id)

    def approve_revision(self, revision_id: str, approver_id: str,
                         content_hash: str, reason: str) -> dict:
        self._conn.execute(text(
            "INSERT INTO tenant_role_revision_approvals "
            "(installation_id,tenant_id,revision_id,content_hash,approver_id,reason) VALUES "
            "(app.current_installation(),app.current_tenant(),CAST(:rid AS uuid),:hash,CAST(:actor AS uuid),:reason)"
        ), {"rid": revision_id, "hash": content_hash, "actor": approver_id, "reason": reason})
        result = self._conn.execute(text(
            "UPDATE tenant_role_revisions SET status='APPROVED',approved_by=CAST(:actor AS uuid),"
            "row_version=row_version+1,updated_at=now() WHERE id=CAST(:rid AS uuid) "
            "AND status='PENDING_APPROVAL' AND content_hash=:hash AND proposed_by<>CAST(:actor AS uuid)"
        ), {"rid": revision_id, "hash": content_hash, "actor": approver_id})
        if result.rowcount != 1:
            raise InvalidTransition("核准條件已改變")
        self._audit("authorization.role.approve", "tenant_role_revision", revision_id,
                    approver_id, content_hash, {})
        return self.get_revision(revision_id)

    def activate_revision(self, revision_id: str, actor_id: str, expected_version: int) -> dict:
        row = self._conn.execute(text(
            "SELECT id,role_code,status,row_version FROM tenant_role_revisions "
            "WHERE id=CAST(:rid AS uuid) FOR UPDATE"
        ), {"rid": revision_id}).first()
        if row is None:
            raise InvalidTransition("角色版本不存在")
        if row.row_version != expected_version:
            raise VersionConflict("角色版本已被其他人更新")
        if row.status not in {"APPROVED", "IMPACT_PREVIEW"}:
            raise InvalidTransition("角色尚未核准")
        role_id = self._conn.execute(text(
            "INSERT INTO tenant_roles (installation_id,tenant_id,code,name,status) VALUES "
            "(app.current_installation(),app.current_tenant(),:code,:code,'active') "
            "ON CONFLICT (tenant_id,code) DO UPDATE SET status='active' RETURNING id"
        ), {"code": row.role_code}).scalar_one()
        # 0020：runtime 授權改走受信任的 SECURITY DEFINER 函式；app_api 已被 REVOKE
        # role_capability_grants 的直接 INSERT/DELETE（C2-D 信任邊界下沉）。
        self._conn.execute(text(
            "SELECT app.apply_role_revision_grants(CAST(:role_id AS uuid), CAST(:rid AS uuid))"
        ), {"role_id": role_id, "rid": revision_id})
        self._conn.execute(text(
            "UPDATE tenant_role_revisions SET status='RETIRED',row_version=row_version+1,updated_at=now() "
            "WHERE role_code=:code AND status='ACTIVE' AND id<>CAST(:rid AS uuid)"
        ), {"code": row.role_code, "rid": revision_id})
        self._conn.execute(text(
            "UPDATE tenant_role_revisions SET status='ACTIVE',row_version=row_version+1,updated_at=now() "
            "WHERE id=CAST(:rid AS uuid)"
        ), {"rid": revision_id})
        self._conn.execute(text(
            "UPDATE sessions SET revoked_at=COALESCE(revoked_at,now()) WHERE principal_id IN "
            "(SELECT principal_id FROM role_assignments WHERE role_id=CAST(:role_id AS uuid) AND status='active')"
        ), {"role_id": role_id})
        self._audit("authorization.role.activate", "tenant_role_revision", revision_id,
                    actor_id, str(expected_version), {"role_code": row.role_code})
        return self.get_revision(revision_id)

    def assign_role(self, values: dict, idempotency_key: str,
                    request_hash: str, actor_id: str) -> dict:
        replay = self._conn.execute(text(
            "SELECT id,principal_id,role_id,site_id,status,valid_from,valid_until,request_hash "
            "FROM role_assignments WHERE idempotency_key=:key"
        ), {"key": idempotency_key}).first()
        if replay is not None:
            if replay.request_hash != request_hash:
                raise IdempotencyConflict("同一 Idempotency-Key 的指派內容不同")
            return {k: (str(v) if v is not None and k in {"id", "principal_id", "role_id", "site_id"} else v)
                    for k, v in replay._mapping.items() if k != "request_hash"}
        role_id = self._conn.execute(text(
            "SELECT id FROM tenant_roles WHERE code=:code AND status='active'"
        ), {"code": values["role_code"]}).scalar()
        if role_id is None:
            raise InvalidTransition("角色尚未啟用")
        existing = self._conn.execute(text(
            "SELECT id,principal_id,role_id,site_id,status,valid_from,valid_until FROM role_assignments "
            "WHERE principal_id=CAST(:principal AS uuid) AND role_id=CAST(:role AS uuid) "
            "AND site_id IS NOT DISTINCT FROM CAST(:site AS uuid) AND status='active'"
        ), {"principal": values["principal_id"], "role": role_id, "site": values["site_id"]}).first()
        if existing is None:
            existing = self._conn.execute(text(
                "INSERT INTO role_assignments (installation_id,tenant_id,principal_id,role_id,site_id,valid_until,"
                "idempotency_key,request_hash,created_by,reason) "
                "VALUES (app.current_installation(),app.current_tenant(),CAST(:principal AS uuid),"
                "CAST(:role AS uuid),CAST(:site AS uuid),CAST(:until AS timestamptz),:key,:request_hash,"
                "CAST(:actor AS uuid),:reason) "
                "RETURNING id,principal_id,role_id,site_id,status,valid_from,valid_until"
            ), {"principal": values["principal_id"], "role": role_id,
                 "site": values["site_id"], "until": values["valid_until"],
                 "key": idempotency_key, "request_hash": request_hash,
                 "actor": actor_id, "reason": values["reason"]}).first()
        else:
            raise InvalidTransition("這個角色已在相同範圍指派給此人")
        self._conn.execute(text(
            "UPDATE sessions SET revoked_at=COALESCE(revoked_at,now()) WHERE principal_id=CAST(:principal AS uuid)"
        ), {"principal": values["principal_id"]})
        self._audit("authorization.role.assign", "role_assignment", str(existing.id),
                    actor_id, request_hash, {"principal_id": values["principal_id"],
                                             "role_code": values["role_code"]})
        return {k: (str(v) if v is not None and k in {"id", "principal_id", "role_id", "site_id"} else v)
                for k, v in existing._mapping.items()}

    def get_assignment(self, assignment_id: str) -> dict | None:
        row = self._conn.execute(text(
            "SELECT id,principal_id,role_id,site_id,status,valid_from,valid_until FROM role_assignments "
            "WHERE id=CAST(:id AS uuid)"
        ), {"id": assignment_id}).first()
        if row is None:
            return None
        return {k: (str(v) if v is not None and k in {"id", "principal_id", "role_id", "site_id"} else v)
                for k, v in row._mapping.items()}

    def revoke_assignment(self, assignment_id: str, actor_id: str, reason: str) -> dict:
        row = self._conn.execute(text(
            "UPDATE role_assignments SET status='revoked',valid_until=COALESCE(valid_until,now()) "
            "WHERE id=CAST(:id AS uuid) AND status='active' "
            "RETURNING id,principal_id,role_id,site_id,status,valid_from,valid_until"
        ), {"id": assignment_id}).first()
        if row is None:
            raise InvalidTransition("角色指派不存在或已撤銷")
        self._conn.execute(text(
            "UPDATE sessions SET revoked_at=COALESCE(revoked_at,now()) WHERE principal_id=:principal"
        ), {"principal": row.principal_id})
        self._audit("authorization.role.revoke", "role_assignment", assignment_id,
                    actor_id, reason, {"principal_id": str(row.principal_id)})
        return {k: (str(v) if v is not None and k in {"id", "principal_id", "role_id", "site_id"} else v)
                for k, v in row._mapping.items()}
