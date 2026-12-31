"""Read-only smoke test for the 29 FE-1B through FE-1F operations + live OpenAPI check.

Usage:
    python backend/scripts/smoke_test_endpoints.py --base-url http://localhost:8000
    python backend/scripts/smoke_test_endpoints.py --base-url https://api.example.com --schema backend/schema.yml

Makes zero state-changing calls (all authenticated endpoints reject anonymous requests
with 401; feature-gated public offers return 404 JSON; empty POST /contact/ returns 400 JSON).
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path

EXPECTED_NEW_OPS = [
    # FE-1B Admin Customers (5)
    ("GET", "/api/v1/admin/customers/", 401),
    ("GET", "/api/v1/admin/customers/stats/", 401),
    ("GET", "/api/v1/admin/customers/1/", 401),
    ("POST", "/api/v1/admin/customers/1/block/", 401),
    ("POST", "/api/v1/admin/customers/1/unblock/", 401),
    # FE-1C Public Offers (2) — feature-gated 404 while MARKETPLACE_* flags are False
    ("GET", "/api/v1/promotions/marketplace/offers/", 404),
    ("GET", "/api/v1/promotions/marketplace/offers/PLAT10/", 404),
    # FE-1D Contact Us & Admin Inquiries (5)
    ("POST", "/api/v1/contact/", 400),
    ("GET", "/api/v1/admin/contact-messages/", 401),
    ("GET", "/api/v1/admin/contact-messages/stats/", 401),
    ("GET", "/api/v1/admin/contact-messages/00000000-0000-4000-8000-000000000001/", 401),
    ("PATCH", "/api/v1/admin/contact-messages/00000000-0000-4000-8000-000000000001/status/", 401),
    # FE-1F Phase 2 Gift Card Customer APIs (8)
    ("GET", "/api/v1/gift-cards/", 401),
    ("GET", "/api/v1/gift-cards/00000000-0000-4000-8000-000000000001/", 401),
    ("POST", "/api/v1/gift-cards/purchase/", 401),
    ("GET", "/api/v1/gift-cards/purchases/", 401),
    ("GET", "/api/v1/gift-cards/purchases/00000000-0000-4000-8000-000000000001/", 401),
    ("POST", "/api/v1/gift-cards/balance/", 401),
    ("GET", "/api/v1/gift-cards/00000000-0000-4000-8000-000000000001/transactions/", 401),
    ("POST", "/api/v1/gift-cards/redeem/", 401),
    # FE-1F Phase 3 Gift Card Admin APIs (9)
    ("GET", "/api/v1/admin/gift-cards/", 401),
    ("GET", "/api/v1/admin/gift-cards/stats/", 401),
    ("GET", "/api/v1/admin/gift-cards/reconciliation/", 401),
    ("GET", "/api/v1/admin/gift-cards/purchases/", 401),
    ("GET", "/api/v1/admin/gift-cards/purchases/00000000-0000-4000-8000-000000000001/", 401),
    ("GET", "/api/v1/admin/gift-cards/00000000-0000-4000-8000-000000000001/", 401),
    ("GET", "/api/v1/admin/gift-cards/00000000-0000-4000-8000-000000000001/transactions/", 401),
    ("POST", "/api/v1/admin/gift-cards/00000000-0000-4000-8000-000000000001/suspend/", 401),
    ("POST", "/api/v1/admin/gift-cards/00000000-0000-4000-8000-000000000001/reactivate/", 401),
]


# HTTP Req
def http_req(base_url: str, method: str, path: str, *, timeout: int = 15):
    url = base_url.rstrip("/") + path
    body = b"{}" if method in ("POST", "PATCH") else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace"), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace"), exc.headers.get("Content-Type", "")


# Main
def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test 29 FE-1G API operations and OpenAPI schema.")
    parser.add_argument("--base-url", required=True, help="Target API origin (e.g. https://api.example.com)")
    parser.add_argument("--schema", help="Optional local schema.yml path to compare against /api/schema/ (requires PyYAML).")
    args = parser.parse_args()

    failed = 0
    for method, path, expected in EXPECTED_NEW_OPS:
        code, _, ct = http_req(args.base_url, method, path)
        ok = code == expected and "application/json" in ct
        if not ok:
            failed += 1
        print(f"{'OK  ' if ok else 'FAIL'} {method:5s} {path} -> {code} (expected {expected}) [{ct}]")

    print(f"\nSmoke test summary: {len(EXPECTED_NEW_OPS) - failed}/{len(EXPECTED_NEW_OPS)} exact JSON matches")

    if args.schema:
        try:
            import yaml
        except ImportError:
            print("PyYAML not installed; skipping schema diff.", file=sys.stderr)
            return 1 if failed else 0
        sc_code, live_yaml, _ = http_req(args.base_url, "GET", "/api/schema/")
        if sc_code != 200:
            print(f"FAIL GET /api/schema/ -> {sc_code}")
            return 1
        ws_doc = yaml.safe_load(Path(args.schema).read_text(encoding="utf-8"))
        live_doc = yaml.safe_load(live_yaml)

        def extract(doc):
            out = {}
            for p, methods in doc.get("paths", {}).items():
                for m, spec in methods.items():
                    if m.lower() in {"get", "post", "put", "patch", "delete"}:
                        out[(m.upper(), p)] = spec.get("operationId")
            return out

        ws_ops = extract(ws_doc)
        live_ops = extract(live_doc)
        missing = sorted(set(ws_ops) - set(live_ops))
        extra = sorted(set(live_ops) - set(ws_ops))
        print(f"Workspace schema: {len(ws_doc['paths'])} paths / {len(ws_ops)} ops")
        print(f"Remote schema:    {len(live_doc['paths'])} paths / {len(live_ops)} ops")
        print(f"Missing in remote ({len(missing)}): {missing[:10]}{'...' if len(missing) > 10 else ''}")
        print(f"Extra in remote   ({len(extra)}): {extra[:10]}{'...' if len(extra) > 10 else ''}")
        if missing or extra:
            failed += 1

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
