# BCA-3 · Dependency Configuration Report

> **Outcome:** Eliminated dependency drift between `requirements.txt` and `requirements.lock` without upgrading, downgrading, or removing any pinned package version.

## 1. Pre-Consolidation Drift Comparison

| Metric | Result |
| --- | --- |
| Packages only in `requirements.txt` | **0** (`ONLY_IN_TXT=[]`) |
| Version mismatches between `requirements.txt` & `requirements.lock` | **0** (`VERSION_DIFF=[]`) |
| Packages only in `requirements.lock` | **6**: `cffi==2.1.1`, `cryptography==51.0.1`, `font-roboto==0.0.1`, `gunicorn==21.2.0`, `pycparser==3.12`, `reportlab==5.2.0` |
| `Dockerfile` source | `requirements.lock` (`Dockerfile:15,17`) |
| `requirements.txt` repo references | `FRONTEND_INTEGRATION.md:39` (updated to `requirements.lock`) |
| `requirements.in` repo references | `0` (direct-dependency manifest) |

## 2. Classification of the 6 Missing Packages

| Package & Version | Classification | Evidence |
| --- | --- | --- |
| `cryptography==51.0.1` | **Direct runtime** | `core/security/envelope.py:23-24`, `core/security/kms.py:20-21` |
| `reportlab==5.2.0` | **Direct runtime** | `orders/invoice_pdf.py:6-11` |
| `font-roboto==0.0.1` | **Direct runtime** | `orders/invoice_pdf.py:5,13-14` |
| `gunicorn==21.2.0` | **Direct production WSGI** | `Dockerfile` `CMD` (Linux container runtime) |
| `cffi==2.1.1` | **Transitive** | Dependency of `cryptography` |
| `pycparser==3.12` | **Transitive** | Dependency of `cffi` |

## 3. Canonical Structure Implemented

- **`requirements.in`** — canonical direct project dependencies (unchanged).
- **`requirements.lock`** — canonical pinned lockfile installed by `Dockerfile` (unchanged).
- **`requirements.txt`** — replaced stale duplicate pin list with compatibility wrapper:
  ```text
  # Compatibility entry point (BCA-3).
  # Canonical direct dependencies: requirements.in
  # Canonical pinned lockfile (used by Dockerfile): requirements.lock
  -r requirements.lock
  ```
- **`FRONTEND_INTEGRATION.md`** — updated native setup command to `pip install -r requirements.lock`.
- Backup of original `requirements.txt` and `FRONTEND_INTEGRATION.md` stored in session scratch `bca3_backup\` (note: copy outside session scratch if long-term retention outside Git is desired).

## 4. Verification

- `python -m pip check`: **`No broken requirements found.`** (`EXIT=0`).
- Zero package upgrades, downgrades, or installations performed in `venv` or Docker.
