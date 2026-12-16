"""Pre-Trained Document Class Pack Builder (Export & Import Ready-to-Use AI Knowledge).

Bundles everything that makes a Document Class 'smart & ready to use' on Day 1:
- Document Class schema (fields, regex, validation rules, auto-classification keywords)
- Approved Learning Rules (corrections learned during master training)
- Learned Field Aliases (label variations discovered across real vendor layouts)
- Document Templates (zonal layout templates)
- Matching Dynamic Workflows (validation, multi-verificator, export configs)

100% Offline portable JSON bundle (`ocr_pretrained_pack_v1`).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.db import (
    get_conn,
    list_document_classes,
    list_document_templates,
    list_learned_field_aliases,
    list_workflows,
    save_workflow,
    upsert_document_class,
    upsert_learned_field_alias,
)


def export_pretrained_class_pack(
    pack_name: str,
    class_codes: List[str],
    description: str = "",
    author: str = "vendor",
) -> Dict[str, Any]:
    """Export selected Document Classes + all their trained learning rules, aliases, templates, and workflows."""
    wanted = {str(c).strip().lower() for c in (class_codes or []) if str(c).strip()}
    all_classes = list_document_classes(active_only=False)
    selected_classes = [c for c in all_classes if not wanted or str(c.get("code") or "").lower() in wanted]
    selected_codes = {str(c.get("code") or "").lower() for c in selected_classes}

    # 1. Approved learning rules for selected classes
    learning_rules: List[Dict[str, Any]] = []
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT doc_type, field_name, raw_value, corrected_value, status
                    FROM learned_corrections
                    WHERE status = 'approved'
                    ORDER BY id ASC
                    """
                )
                for r in cur.fetchall():
                    d = dict(r)
                    dt = str(d.get("doc_type") or "all").lower()
                    if not selected_codes or dt in selected_codes or dt == "all":
                        learning_rules.append(d)
    except Exception:
        pass

    # 2. Learned field aliases
    aliases = [
        {
            "doc_type": a.get("doc_type"),
            "field_name": a.get("field_name"),
            "alias_label": a.get("alias_label"),
        }
        for a in list_learned_field_aliases()
        if not selected_codes or str(a.get("doc_type") or "").lower() in selected_codes
    ]

    # 3. Document templates
    templates = [
        {
            "name": t.get("name"),
            "doc_type": t.get("doc_type"),
            "description": t.get("description") or "",
            "match_keywords": t.get("match_keywords") or [],
            "fields": t.get("fields") or [],
            "is_active": bool(t.get("is_active", True)),
        }
        for t in list_document_templates(active_only=False)
        if not selected_codes or str(t.get("doc_type") or "").lower() in selected_codes
    ]

    # 4. Matching workflows (strip sensitive credentials from export_destinations before exporting)
    workflows: List[Dict[str, Any]] = []
    for w in list_workflows(active_only=False):
        w_types = [str(x).lower() for x in (w.get("doc_types") or [])]
        if selected_codes and not any(t in selected_codes for t in w_types):
            continue
        clean_dests = []
        for dest in (w.get("export_destinations") or []):
            if not isinstance(dest, dict):
                continue
            cd = dict(dest)
            for secret_k in ("dsn", "auth_header_value", "auth_password"):
                if cd.get(secret_k):
                    cd[secret_k] = ""
            clean_dests.append(cd)
        workflows.append(
            {
                "name": w.get("name"),
                "description": w.get("description") or "",
                "doc_types": w_types,
                "priority": int(w.get("priority") or 20),
                "is_active": bool(w.get("is_active", True)),
                "require_validation_pass": bool(w.get("require_validation_pass", True)),
                "require_admin_approval": bool(w.get("require_admin_approval", False)),
                "auto_approve_threshold": float(w.get("auto_approve_threshold") or 0.9),
                "lock_export_until_done": bool(w.get("lock_export_until_done", True)),
                "auto_export_formats": w.get("auto_export_formats") or ["xlsx", "json", "pdf"],
                "export_fields": w.get("export_fields") or [],
                "export_filename_pattern": w.get("export_filename_pattern") or "",
                "export_destinations": clean_dests,
                "steps": w.get("steps") or [],
            }
        )

    clean_classes = [
        {
            "code": c.get("code"),
            "name": c.get("name"),
            "icon": c.get("icon") or "📄",
            "description": c.get("description") or "",
            "auto_keywords": c.get("auto_keywords") or [],
            "metadata_schema": c.get("metadata_schema") or [],
            "retention_days": c.get("retention_days"),
            "min_confidence": float(c.get("min_confidence") or 0.75),
            "is_active": bool(c.get("is_active", True)),
        }
        for c in selected_classes
    ]

    return {
        "format": "ocr_pretrained_pack_v1",
        "pack_name": str(pack_name or "Custom Pre-Trained Pack").strip()[:120],
        "description": str(description or "").strip()[:300],
        "author": str(author or "vendor"),
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "classes": len(clean_classes),
            "learning_rules": len(learning_rules),
            "field_aliases": len(aliases),
            "templates": len(templates),
            "workflows": len(workflows),
        },
        "classes": clean_classes,
        "learning_rules": learning_rules,
        "field_aliases": aliases,
        "templates": templates,
        "workflows": workflows,
    }


def import_pretrained_class_pack(bundle: Dict[str, Any], actor: str = "admin") -> Dict[str, Any]:
    """Import a Pre-Trained Class Pack bundle idempotently and retrain local ML classifier."""
    if not isinstance(bundle, dict) or bundle.get("format") != "ocr_pretrained_pack_v1":
        raise ValueError("Format file bukan Pre-Trained Class Pack yang valid ('ocr_pretrained_pack_v1').")

    imported = {"classes": 0, "learning_rules": 0, "field_aliases": 0, "templates": 0, "workflows": 0}

    # 1. Upsert classes
    for c in (bundle.get("classes") or []):
        if not isinstance(c, dict) or not c.get("code"):
            continue
        upsert_document_class(
            code=str(c["code"]),
            name=str(c.get("name") or c["code"]),
            icon=str(c.get("icon") or "📄"),
            description=str(c.get("description") or ""),
            auto_keywords=list(c.get("auto_keywords") or []),
            metadata_schema=list(c.get("metadata_schema") or []),
            retention_days=c.get("retention_days"),
            min_confidence=float(c.get("min_confidence") or 0.75),
            is_active=bool(c.get("is_active", True)),
        )
        imported["classes"] += 1

    # 2. Upsert learned field aliases
    for a in (bundle.get("field_aliases") or []):
        if not isinstance(a, dict):
            continue
        res = upsert_learned_field_alias(
            doc_type=str(a.get("doc_type") or "all"),
            field_name=str(a.get("field_name") or ""),
            alias_label=str(a.get("alias_label") or ""),
            created_by=f"pack:{actor}",
        )
        if res:
            imported["field_aliases"] += 1

    # 3. Insert approved learning rules (skip exact duplicates)
    rules = bundle.get("learning_rules") or []
    if rules:
        with get_conn() as conn:
            with conn.cursor() as cur:
                for r in rules:
                    if not isinstance(r, dict):
                        continue
                    dt = str(r.get("doc_type") or "all").strip().lower()
                    fn = str(r.get("field_name") or "*").strip()
                    wv = str(r.get("raw_value") or r.get("wrong_value") or "").strip()
                    cv = str(r.get("corrected_value") or r.get("correct_value") or "").strip()
                    if not wv or not cv:
                        continue
                    cur.execute(
                        """
                        INSERT INTO learned_corrections (doc_type, field_name, raw_value, corrected_value, status, created_by, approved_by, approved_at)
                        VALUES (%s, %s, %s, %s, 'approved', %s, %s, NOW())
                        ON CONFLICT (doc_type, field_name, raw_value) DO NOTHING
                        RETURNING id
                        """,
                        (dt, fn, wv, cv, f"pack:{actor}", f"pack:{actor}"),
                    )
                    if cur.fetchone():
                        imported["learning_rules"] += 1
            conn.commit()

    # 4. Import workflows (only if same name doesn't exist yet)
    existing_wf_names = {str(w.get("name") or "").strip().lower() for w in list_workflows(active_only=False)}
    for w in (bundle.get("workflows") or []):
        if not isinstance(w, dict) or not w.get("name"):
            continue
        if str(w["name"]).strip().lower() in existing_wf_names:
            continue
        save_workflow(w, actor=f"pack:{actor}")
        existing_wf_names.add(str(w["name"]).strip().lower())
        imported["workflows"] += 1

    # 5. Retrain local ML classifier so new classes/keywords/rules activate immediately
    try:
        from app.ml_classifier import retrain_ml_classifier

        retrain_ml_classifier()
    except Exception:
        pass

    return {
        "ok": True,
        "pack_name": bundle.get("pack_name") or "Pre-Trained Pack",
        "imported": imported,
    }
