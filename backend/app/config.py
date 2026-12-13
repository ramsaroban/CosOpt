from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "COSOPT_DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'data' / 'cosopt.db'}"
        )
    )
    max_upload_bytes: int = field(
        default_factory=lambda: int(float(os.getenv("COSOPT_MAX_UPLOAD_MB", "10")) * 1024 * 1024)
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _split_csv(
            os.getenv("COSOPT_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
        )
    )
    sample_data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("COSOPT_SAMPLE_DATA_DIR", str(REPO_ROOT / "sample_data")))
    )
    max_reported_row_errors: int = 200


settings = Settings()
