"""Initialize PostgreSQL database (OCR_Onpremises_db), tables, indexes, and default admin."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import ADMIN_USERNAME, DB_URL  # noqa: E402
from app.db import init_schema_and_seed  # noqa: E402


def main() -> None:
    print(f"Menghubungkan ke PostgreSQL: {DB_URL}")
    info = init_schema_and_seed()
    status = "BARU DIBUAT" if info["database_created"] else "SUDAH ADA"
    print(f"Database '{info['database']}' -> {status}")
    print(f"Tabel aktif ({len(info['tables'])}): {', '.join(info['tables'])}")
    print(f"Default admin user siap: '{ADMIN_USERNAME}'")


if __name__ == "__main__":
    main()
