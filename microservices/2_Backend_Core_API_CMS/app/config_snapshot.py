"""1-Click Environment Configuration Migration Snapshot (Dev -> Staging -> Production).

Exports and imports a complete, portable JSON bundle of an OCR On-Premise deployment's
configuration without touching runtime OCR history or sensitive secrets:
- Document Classes & Metadata Schemas
- Dynamic Workflows & External Export Destinations
- Layout Templates (excluding stale [Auto-Learn] fixed-doc templates)
- Approved Learning Rules & Field Aliases
- Custom Vocabulary Corrections
- Enterprise DMS Connector Settings & Field Mapping (passwords redacted by default)

100% On-Premise / Air-Gapped compatible.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from app.db import (
    add_vocabulary_words,
    create_document_template,
    get_conn,
    get_system_settings,
    list_document_classes,
    list_document_templates,
    list_learned_field_aliases,
    list_vocabulary,
    list_workflows,
    save_system_settings,
    save_workflow,
    update_document_template,
    upsert_document_class,
    upsert_learned_field_alias,
    write_audit_log,
)

DMS_SAFE_SETTINGS_KEYS = [
    "dms_provider",
    "dms_base_url",
    "dms_repository_id",
    "dms_username",
    "dms_verify_ssl",
    "dms_poll_seconds",
    "dms_engine",
    "dms_doc_type",
    "dms_status_mode",
    "dms_search_property_id",
    "dms_search_value",
    "dms_in_progress_value",
    "dms_done_value",
    "dms_workflow_state_done_id",
    "dms_upload_searchable_pdf",
    "dms_field_mapping_json",
    "default_ocr_engine",
    "max_file_size_mb",
    "max_pdf_pages",
    "pdf_render_dpi",
]


def export_config_snapshot(snapshot_name: str = "OCR On-Premise Config Snapshot") -> Dict[str, Any]:
    """Export all portable configurations into a single JSON snapshot."""
    classes = list_document_classes(active_only=False)
    workflows = list_workflows()
    templates = [
        t for t in list_document_templates()
        if not str(t.get("name") or "").startswith("[Auto-Learn]")
    ]
    field_aliases = list_learned_field_aliases()
    vocabulary = list_vocabulary()

    learning_rules: List[Dict[str, Any]] = []
    with get_conn() as conn, conn.cursor() as cur:
        try:
            cur.execute(
                """
                SELECT doc_type, field_name, wrong_value, correct_value, status, hit_count
                FROM ocr_learning_rules
                WHERE status = 'approved'
                ORDER BY id ASC
                """
            )
            learning_rules = [dict(r) for r in cur.fetchall()]
        except Exception:
            learning_rules = []

    raw_settings = get_system_settings()
    portable_settings = {
        k: raw_settings[k]
        for k in DMS_SAFE_SETTINGS_KEYS
        if k in raw_settings and raw_settings[k] is not None
    }

    return {
        "snapshot_version": "2.0",
        "snapshot_name": snapshot_name.strip() or "OCR On-Premise Config Snapshot",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "classes": len(classes),
            "workflows": len(workflows),
            "templates": len(templates),
            "learning_rules": len(learning_rules),
            "field_aliases": len(field_aliases),
            "vocabulary": len(vocabulary),
            "settings": len(portable_settings),
        },
        "classes": classes,
        "workflows": workflows,
        "templates": templates,
        "learning_rules": learning_rules,
        "field_aliases": field_aliases,
        "vocabulary": vocabulary,
        "settings": portable_settings,
    }


def import_config_snapshot(bundle: Dict[str, Any], actor: str = "admin") -> Dict[str, Any]:
    """Idempotently import a configuration snapshot into this server (Staging / Production)."""
    if not isinstance(bundle, dict) or "snapshot_version" not in bundle:
        raise ValueError("Format file Snapshot tidak valid (snapshot_version tidak ditemukan).")

    imported = {
        "classes": 0,
        "workflows": 0,
        "templates": 0,
        "learning_rules": 0,
        "field_aliases": 0,
        "vocabulary": 0,
        "settings": 0,
    }

    # 1. Document Classes & Metadata Schemas (upsert by code)
    for cls in bundle.get("classes") or []:
        if not isinstance(cls, dict) or not cls.get("code"):
            continue
        try:
            upsert_document_class(
                code=str(cls["code"]),
                name=str(cls.get("name") or cls["code"].upper()),
                icon=str(cls.get("icon") or "📄"),
                description=str(cls.get("description") or ""),
                auto_keywords=list(cls.get("auto_keywords") or []),
                metadata_schema=list(cls.get("metadata_schema") or []),
                retention_days=cls.get("retention_days"),
                min_confidence=float(cls.get("min_confidence") or 0.7),
                is_active=bool(cls.get("is_active", True)),
            )
            imported["classes"] += 1
        except Exception:
            pass

    # 2. Workflows (idempotent upsert by name)
    existing_wfs = {str(w.get("name") or "").strip().lower(): w.get("id") for w in list_workflows()}
    for wf in bundle.get("workflows") or []:
        if not isinstance(wf, dict) or not wf.get("name"):
            continue
        try:
            wf_copy = dict(wf)
            match_id = existing_wfs.get(str(wf["name"]).strip().lower())
            wf_copy.pop("id", None)
            save_workflow(wf_copy, actor=actor, wf_id=int(match_id) if match_id else None)
            imported["workflows"] += 1
        except Exception:
            pass

    # 3. Layout Templates (idempotent upsert by name)
    existing_tpls = {str(t.get("name") or "").strip().lower(): t.get("id") for t in list_document_templates()}
    for tpl in bundle.get("templates") or []:
        if not isinstance(tpl, dict) or not tpl.get("name"):
            continue
        try:
            match_id = existing_tpls.get(str(tpl["name"]).strip().lower())
            if match_id:
                update_document_template(
                    template_id=str(match_id),
                    name=str(tpl.get("name") or ""),
                    doc_type=str(tpl.get("doc_type") or "general"),
                    match_keywords=list(tpl.get("match_keywords") or []),
                    fields_schema=list(tpl.get("fields_schema") or []),
                    is_active=bool(tpl.get("is_active", True)),
                )
            else:
                create_document_template(
                    name=str(tpl.get("name") or ""),
                    doc_type=str(tpl.get("doc_type") or "general"),
                    match_keywords=list(tpl.get("match_keywords") or []),
                    fields_schema=list(tpl.get("fields_schema") or []),
                    created_by=actor,
                )
            imported["templates"] += 1
        except Exception:
            pass

    # 4. Learning Rules (idempotent insert)
    with get_conn() as conn, conn.cursor() as cur:
        for rule in bundle.get("learning_rules") or []:
            if not isinstance(rule, dict) or not rule.get("wrong_value") or not rule.get("correct_value"):
                continue
            try:
                cur.execute(
                    """
                    SELECT id FROM ocr_learning_rules
                    WHERE doc_type = %s AND field_name = %s AND LOWER(wrong_value) = LOWER(%s)
                    LIMIT 1
                    """,
                    (str(rule.get("doc_type") or "general"), str(rule.get("field_name") or ""), str(rule["wrong_value"])),
                )
                if not cur.fetchone():
                    cur.execute(
                        """
                        INSERT INTO ocr_learning_rules (doc_type, field_name, wrong_value, correct_value, status, created_by)
                        VALUES (%s, %s, %s, %s, 'approved', %s)
                        """,
                        (
                            str(rule.get("doc_type") or "general"),
                            str(rule.get("field_name") or ""),
                            str(rule["wrong_value"]),
                            str(rule["correct_value"]),
                            actor,
                        ),
                    )
                imported["learning_rules"] += 1
            except Exception:
                pass
        conn.commit()

    # 5. Field Aliases
    for al in bundle.get("field_aliases") or []:
        if not isinstance(al, dict) or not al.get("alias_label"):
            continue
        try:
            upsert_learned_field_alias(
                doc_type=str(al.get("doc_type") or "general"),
                field_name=str(al.get("field_name") or ""),
                alias_label=str(al["alias_label"]),
                created_by=actor,
            )
            imported["field_aliases"] += 1
        except Exception:
            pass

    # 6. Vocabulary
    vocab_words = [
        str(v.get("word") or v.get("correct_word") or "").strip()
        for v in (bundle.get("vocabulary") or [])
        if isinstance(v, dict) and (v.get("word") or v.get("correct_word"))
    ]
    if vocab_words:
        try:
            add_vocabulary_words(vocab_words, category="snapshot_import", created_by=actor)
            imported["vocabulary"] = len(vocab_words)
        except Exception:
            pass

    # 7. Portable Settings (DMS mapping & safe system settings; never overwrites secrets/passwords)
    raw_set = bundle.get("settings") or {}
    if isinstance(raw_set, dict):
        safe_updates = {k: v for k, v in raw_set.items() if k in DMS_SAFE_SETTINGS_KEYS}
        if safe_updates:
            save_system_settings(safe_updates, updated_by=actor)
            imported["settings"] = len(safe_updates)

    write_audit_log(
        actor=actor,
        auth_method="admin",
        action="config.snapshot_import",
        resource_type="system_settings",
        details={"snapshot_name": bundle.get("snapshot_name"), "imported": imported},
    )

    return {
        "ok": True,
        "snapshot_name": bundle.get("snapshot_name") or "Config Snapshot",
        "imported": imported,
        "detail": (
            f"Snapshot '{bundle.get('snapshot_name', 'Config')}' berhasil diterapkan: "
            f"{imported['classes']} Class, {imported['workflows']} Workflow, "
            f"{imported['learning_rules']} Learning Rules, {imported['vocabulary']} Kamus, "
            f"{imported['settings']} Pengaturan DMS/Sistem."
        ),
    }
