r"""100% Offline Automated SAST + DAST Security Verification Suite for OCR On-Premise.

Usage:
    .\.venv\Scripts\python.exe scripts\security_audit_sast_dast.py --target http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
import requests

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent


def run_sast() -> tuple[int, int]:
    print("=== [1/2] SAST STATIC CODE AUDIT (app/, loadbalancer/, static/) ===")
    py_rules = [
        ("B307_EVAL_EXEC", r"\b(eval|exec)\s*\("),
        ("B602_SHELL_TRUE", r"shell\s*=\s*True"),
        ("B301_PICKLE_YAML", r"\b(pickle\.loads?|yaml\.load\s*\()"),
        ("B324_WEAK_HASH", r"\bhashlib\.(md5|sha1)\s*\("),
        ("B608_SQL_FSTRING", r"cur\.execute\s*\(\s*f[\'\"]"),
        ("B501_SSL_NOVERIFY", r"verify\s*=\s*False"),
        ("B306_MKTEMP", r"\btempfile\.mktemp\b"),
    ]
    findings = []
    for folder in ("app", "loadbalancer"):
        for p in sorted((BASE_DIR / folder).rglob("*.py")):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for name, pat in py_rules:
                for m in re.finditer(pat, txt):
                    ln = txt[: m.start()].count("\n") + 1
                    findings.append(f"  [FAIL] {name} at {p.relative_to(BASE_DIR)}:{ln}")

    for p in sorted((BASE_DIR / "static").rglob("*.js")):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"\b(eval|document\.write)\s*\(", txt):
            ln = txt[: m.start()].count("\n") + 1
            findings.append(f"  [FAIL] JS_UNSAFE_EVAL at {p.relative_to(BASE_DIR)}:{ln}")

    if not findings:
        print("  [PASS] 0 SAST findings (SQLi/B608, eval/exec, shell=True, weak hash, pickle, JS eval).")
        return 1, 0
    for f in findings:
        print(f)
    return 0, len(findings)


def run_dast(target: str) -> tuple[int, int]:
    print(f"\n=== [2/2] DAST LIVE ENDPOINT AUDIT ({target}) ===")
    passed = 0
    failed = 0

    def chk(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if ok:
            passed += 1
            print(f"  [PASS] {name}" + (f" ({detail})" if detail else ""))
        else:
            failed += 1
            print(f"  [FAIL] {name}" + (f" -> {detail}" if detail else ""))

    r = requests.get(f"{target}/user", timeout=5)
    h = {k.lower(): v for k, v in r.headers.items()}
    chk("No Server Banner Disclosure", not h.get("server"), f"server={h.get('server')}")
    chk("X-Frame-Options: DENY (Anti-Clickjacking)", h.get("x-frame-options") == "DENY", str(h.get("x-frame-options")))
    chk("X-Content-Type-Options: nosniff", h.get("x-content-type-options") == "nosniff", str(h.get("x-content-type-options")))
    chk("Content-Security-Policy (Offline Strict)", "default-src 'self'" in (h.get("content-security-policy") or ""), "present")
    chk("Referrer-Policy: no-referrer", h.get("referrer-policy") == "no-referrer", str(h.get("referrer-policy")))
    chk("COOP & CORP same-origin", h.get("cross-origin-opener-policy") == "same-origin" and h.get("cross-origin-resource-policy") == "same-origin")
    chk("No Wildcard CORS (ACAO != *)", h.get("access-control-allow-origin") != "*", f"acao={h.get('access-control-allow-origin')}")

    # API Cache-Control no-store
    r_api = requests.get(f"{target}/api/health", timeout=5)
    ah = {k.lower(): v for k, v in r_api.headers.items()}
    chk("API Cache-Control: no-store", "no-store" in (ah.get("cache-control") or ""), str(ah.get("cache-control")))

    # Unauthenticated access to protected APIs must return 401
    r_unauth_hist = requests.get(f"{target}/api/history", timeout=5)
    chk("Protected /api/history blocks unauthenticated (401)", r_unauth_hist.status_code == 401, f"HTTP {r_unauth_hist.status_code}")

    # Load Balancer dashboard protected (if hitting LB)
    r_lb = requests.get(f"{target}/lb/status", timeout=5)
    if r_lb.status_code != 404:
        chk("Load Balancer /lb/status requires Admin Auth (401)", r_lb.status_code == 401, f"HTTP {r_lb.status_code}")

    # Dangerous TRACE method rejected
    r_trace = requests.request("TRACE", f"{target}/user", timeout=5)
    chk("HTTP TRACE method blocked (405)", r_trace.status_code == 405, f"HTTP {r_trace.status_code}")

    return passed, failed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    p1, f1 = run_sast()
    p2, f2 = run_dast(args.target.rstrip("/"))
    print(f"\n=== SUMMARY: {p1 + p2} PASSED, {f1 + f2} FAILED ===")
    sys.exit(0 if (f1 + f2) == 0 else 1)


if __name__ == "__main__":
    main()
