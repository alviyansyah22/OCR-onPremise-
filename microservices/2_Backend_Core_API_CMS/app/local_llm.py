"""100% Offline Local LLM Fallback Extractor (Ollama / llama.cpp on localhost or private LAN).

Best-practice air-gapped design:
- STRICTLY restricts target endpoint to localhost or RFC1918 private LAN IPs (zero cloud leakage).
- Supports Ollama native API (/api/chat) and OpenAI-compatible local servers (/v1/chat/completions).
- Only fills missing or math-mismatched fields from the active Document Class metadata_schema;
  never overwrites verified high-confidence extractions unless requested.
"""

from __future__ import annotations

import ipaddress
import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests


def is_local_or_private_url(url: str) -> Tuple[bool, str]:
    """Ensure the LLM endpoint is strictly localhost or private LAN (air-gapped safety)."""
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return False, "Format URL tidak valid."
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, "URL harus diawali http:// atau https:// dengan host lokal."

    host = parsed.hostname.lower().strip()
    if host in ("localhost", "host.docker.internal") or host.endswith(".local") or host.endswith(".lan") or host.endswith(".internal"):
        return True, "OK"

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return True, "OK"
        return False, f"IP publik ({host}) ditolak demi keamanan 100% On-Premise/Offline."
    except ValueError:
        return False, f"Domain eksternal ({host}) ditolak. Gunakan localhost, IP LAN (192.168.x.x / 10.x.x.x), atau hostname .local/.internal."


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None
    return None


def test_local_llm_connection(endpoint_url: str, timeout_sec: int = 5) -> Dict[str, Any]:
    """Ping a local Ollama or OpenAI-compatible local LLM server and list available offline models."""
    ok_local, reason = is_local_or_private_url(endpoint_url)
    if not ok_local:
        return {"connected": False, "error": reason, "models": []}

    base = endpoint_url.rstrip("/")
    # Try Ollama /api/tags first
    try:
        r = requests.get(f"{base}/api/tags", timeout=timeout_sec)
        if r.status_code == 200:
            data = r.json()
            models = [m.get("name") for m in (data.get("models") or []) if m.get("name")]
            return {"connected": True, "provider": "ollama", "models": models, "error": ""}
    except Exception:
        pass

    # Try OpenAI-compatible local llama.cpp / vLLM / LM Studio /v1/models
    try:
        r = requests.get(f"{base}/v1/models", timeout=timeout_sec)
        if r.status_code == 200:
            data = r.json()
            models = [m.get("id") for m in (data.get("data") or []) if m.get("id")]
            return {"connected": True, "provider": "openai_compatible_local", "models": models, "error": ""}
    except Exception as exc:
        return {
            "connected": False,
            "provider": "unknown",
            "models": [],
            "error": f"Tidak dapat terhubung ke server LLM lokal di {base}: {exc}",
        }

    return {
        "connected": False,
        "provider": "unknown",
        "models": [],
        "error": f"Server di {base} tidak merespons endpoint /api/tags maupun /v1/models.",
    }


def extract_fields_with_local_llm(
    full_text: str,
    doc_type: str,
    metadata_schema: List[Dict[str, Any]],
    existing_fields: Dict[str, Any],
    endpoint_url: str,
    model_name: str,
    timeout_sec: int = 25,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Ask a local offline LLM to fill missing metadata fields strictly according to schema.

    Returns (extracted_updates_dict, meta_info_dict).
    """
    ok_local, reason = is_local_or_private_url(endpoint_url)
    if not ok_local:
        return {}, {"used": False, "error": reason}

    if not metadata_schema or not (full_text or "").strip():
        return {}, {"used": False, "error": "Skema metadata atau teks OCR kosong."}

    schema_lines = []
    allowed_keys: List[str] = []
    missing_only = []
    for f in metadata_schema:
        k = str(f.get("name") or "").strip()
        if not k:
            continue
        allowed_keys.append(k)
        has_val = bool(str((existing_fields or {}).get(k) or "").strip())
        if not has_val:
            lbl = f.get("label") or k
            ftype = f.get("field_type") or "text"
            req = "WAJIB" if f.get("required") else "opsional"
            missing_only.append((k, f'- "{k}": {lbl} ({ftype}, {req})'))

    # Focus LLM strictly on missing fields (much faster on CPU and avoids bloating output tokens)
    if missing_only:
        allowed_keys = [k for k, _ in missing_only]
        schema_lines = [line for _, line in missing_only[:12]]
    else:
        for f in metadata_schema[:12]:
            k = str(f.get("name") or "").strip()
            if k:
                schema_lines.append(f'- "{k}": {f.get("label") or k}')

    # Compact head + tail text so CPU prompt eval stays fast
    raw_txt = (full_text or "").strip()
    if len(raw_txt) > 1800:
        compact_text = raw_txt[:900] + "\n...\n" + raw_txt[-900:]
    else:
        compact_text = raw_txt

    # Point 3: Local Few-Shot RAG — retrieve 1 most similar verified Golden Document of the same class from PostgreSQL!
    few_shot_block = ""
    few_shot_meta: Dict[str, Any] = {"few_shot_used": False}
    try:
        from app.ml_classifier import find_best_few_shot_example

        ex = find_best_few_shot_example(doc_type=doc_type, full_text=raw_txt)
        if ex and ex.get("fields"):
            ex_json = {k: ex["fields"].get(k) for k in allowed_keys if ex["fields"].get(k)}
            if ex_json:
                ex_raw = (ex.get("full_text") or "").strip()
                ex_txt = (ex_raw[:400] + "\n...\n" + ex_raw[-300:]) if len(ex_raw) > 700 else ex_raw
                few_shot_block = (
                    "\nContoh terverifikasi dokumen serupa:\n"
                    f"Teks:\n{ex_txt}\n"
                    f"JSON:\n{json.dumps(ex_json, ensure_ascii=False)}\n"
                )
                few_shot_meta = {
                    "few_shot_used": True,
                    "few_shot_doc_id": ex.get("document_id"),
                    "few_shot_similarity": ex.get("similarity"),
                }
    except Exception:
        pass

    system_prompt = (
        "Ekstrak nilai field dari teks OCR ke JSON valid. "
        "Hanya kembalikan objek JSON tanpa penjelasan. Jika tidak ada di teks, isi null."
    )

    user_prompt = (
        f"Dokumen: {doc_type}\n"
        f"Field yang dicari:\n"
        + "\n".join(schema_lines)
        + few_shot_block
        + "\nTeks OCR Target:\n"
        + compact_text
        + "\n\nJSON:"
    )

    base = endpoint_url.rstrip("/")
    raw_reply = ""
    provider = ""
    should_try_openai = False

    # 1. Try Ollama /api/chat (with CPU-friendly num_ctx & num_predict caps)
    try:
        r = requests.post(
            f"{base}/api/chat",
            json={
                "model": model_name,
                "stream": False,
                "format": "json",
                "options": {
                    "temperature": 0.0,
                    "num_ctx": 2048,
                    "num_predict": 220,
                },
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout_sec,
        )
        if r.status_code == 200:
            raw_reply = (r.json().get("message") or {}).get("content") or ""
            provider = "ollama"
        elif r.status_code == 404:
            should_try_openai = True
        else:
            return {}, {"used": False, "error": f"Ollama error HTTP {r.status_code}"}
    except requests.exceptions.Timeout:
        # Never retry /v1/chat/completions after a ReadTimeout (prevents 2x timeout hang!)
        return {}, {"used": False, "error": f"Local LLM melebihi batas waktu ({timeout_sec} dtk) di CPU."}
    except requests.exceptions.ConnectionError as exc:
        return {}, {"used": False, "error": f"Local LLM tidak aktif di {base}: {exc}"}
    except Exception:
        should_try_openai = True

    # 2. Only fallback to OpenAI-compatible /v1/chat/completions when endpoint isn't Ollama (404)
    if not raw_reply and should_try_openai:
        try:
            r = requests.post(
                f"{base}/v1/chat/completions",
                json={
                    "model": model_name,
                    "temperature": 0.0,
                    "max_tokens": 220,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout_sec,
            )
            if r.status_code == 200:
                choices = r.json().get("choices") or []
                if choices:
                    raw_reply = (choices[0].get("message") or {}).get("content") or ""
                    provider = "openai_compatible_local"
        except Exception as exc:
            return {}, {"used": False, "error": f"Local LLM tidak dapat dijangkau: {exc}"}

    parsed = _extract_json_object(raw_reply)
    if not parsed:
        return {}, {"used": False, "error": "Respon Local LLM bukan JSON valid."}

    # Only return valid schema keys that have non-empty values
    updates: Dict[str, Any] = {}
    for k in allowed_keys:
        v = parsed.get(k)
        if v is None:
            continue
        s = str(v).strip()
        if s and s.lower() not in ("null", "none", "n/a", "-"):
            updates[k] = s

    return updates, {
        "used": True,
        "provider": provider,
        "model": model_name,
        "filled_count": len(updates),
        **few_shot_meta,
    }


def cleanup_handwriting_with_local_llm(
    raw_text: str,
    endpoint_url: str,
    model_name: str,
    timeout_sec: int = 20,
) -> Tuple[str, Dict[str, Any]]:
    """Use local offline Ollama LLM to gently fix cursive handwriting OCR typos in Indonesian text
    while strictly preserving every number, date, amount, and proper name.
    """
    ok_local, reason = is_local_or_private_url(endpoint_url)
    if not ok_local or not (raw_text or "").strip():
        return raw_text, {"used": False, "error": reason}

    txt = raw_text.strip()
    if len(txt) > 2000:
        return raw_text, {"used": False, "error": "Teks terlalu panjang untuk cleanup CPU cepat."}

    base = endpoint_url.rstrip("/")
    sys_prompt = (
        "Kamu adalah korektor ejaan OCR tulisan tangan Bahasa Indonesia. "
        "Perbaiki HANYA typo karakter OCR yang jelas (misal rnanusia->manusia, tangga1->tanggal, diterirna->diterima). "
        "JANGAN menambah kalimat baru, JANGAN mengubah angka, tanggal, nominal uang, atau nama orang. "
        "Kembalikan HANYA teks yang sudah diperbaiki tanpa penjelasan."
    )
    try:
        r = requests.post(
            f"{base}/api/chat",
            json={
                "model": model_name,
                "stream": False,
                "options": {"temperature": 0.0, "num_ctx": 2048, "num_predict": 450},
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": f"Perbaiki typo OCR tulisan tangan berikut:\n\n{txt}"},
                ],
            },
            timeout=timeout_sec,
        )
        if r.status_code == 200:
            cleaned = ((r.json().get("message") or {}).get("content") or "").strip()
            # Guard against hallucination or truncation (cleaned length must stay within 60%..135% of original)
            if cleaned and 0.60 * len(txt) <= len(cleaned) <= 1.35 * len(txt):
                return cleaned, {"used": True, "model": model_name, "changed": cleaned != txt}
    except Exception:
        pass
    return raw_text, {"used": False}
