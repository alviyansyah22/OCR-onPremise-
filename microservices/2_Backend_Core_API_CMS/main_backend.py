"""TIER 2 — Backend Core API & CMS Server (Lightweight, Zero Local ONNX Load).

Menjalankan seluruh REST API Core (Auth/LDAP, RBAC, PostgreSQL, Workflow, History,
Batch, Export SQL/NAS/REST API, Delivery Queue DLQ, IMAP Watcher, Lisensi Ed25519,
Smart IDP, dan OpenAPI/Postman Docs) sementara seluruh komputasi berat OCR & Vision
didelegasikan via HTTP internal ke Tier 3 (3_OCR_Engine_Service).
"""

from __future__ import annotations

import hmac
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Header, HTTPException
from pydantic import BaseModel

# Ensure local ./app package takes priority over any parent directory
TIER2_DIR = Path(__file__).resolve().parent
if str(TIER2_DIR) not in sys.path:
    sys.path.insert(0, str(TIER2_DIR))

import app.main as core_main  # noqa: E402
import ocr_client  # noqa: E402

# Auto-load cluster_topology.json if configured via LB Dashboard
_TOPO_FILE = TIER2_DIR.parent.parent / "loadbalancer" / "cluster_topology.json"
if _TOPO_FILE.is_file():
    try:
        _topo = json.loads(_TOPO_FILE.read_text(encoding="utf-8"))
        _en_urls = [e["url"] for e in (_topo.get("ocr_engines") or []) if e.get("enabled", True) and e.get("url")]
        if _en_urls:
            ocr_client.update_ocr_engine_nodes(_en_urls, internal_token=_topo.get("internal_token"))
    except Exception:
        pass

# Delegate OCR processing to Tier 3 (3_OCR_Engine_Service) so Tier 2 stays lean & fast!
core_main._process_single_file_bytes = ocr_client.remote_process_ocr_bytes

app = core_main.app


class Tier2ConfigUpdate(BaseModel):
    ocr_engine_urls: List[str] = []
    internal_token: Optional[str] = None


@app.get("/api/tier/status")
def api_tier2_status():
    """Return live 3-Tier architecture health (Tier 2 Backend + connected Tier 3 OCR Engine nodes)."""
    nodes = ocr_client.check_ocr_engines_health()
    return {
        "service": "2_Backend_Core_API_CMS",
        "mode": "3-tier-microservices",
        "ocr_engine_nodes_configured": list(ocr_client.OCR_ENGINE_NODES),
        "ocr_engine_nodes_online": sum(1 for n in nodes if n.get("online")),
        "nodes": nodes,
    }


@app.post("/api/tier/config")
def api_tier2_update_config(
    payload: Tier2ConfigUpdate,
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
) -> Dict[str, Any]:
    cur_tok = ocr_client.INTERNAL_OCR_TOKEN
    if cur_tok and (not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), cur_tok)):
        raise HTTPException(status_code=403, detail="X-Internal-Token tidak valid.")
    updated = ocr_client.update_ocr_engine_nodes(payload.ocr_engine_urls, internal_token=payload.internal_token)
    return {"status": "updated", "ocr_engine_nodes_configured": updated}
