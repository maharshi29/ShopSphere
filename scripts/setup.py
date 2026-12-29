"""Generate local credentials once, without overwriting an existing setup."""

import os
import secrets
from pathlib import Path

if not Path(".env").exists():
    os.umask(0o077)
    with open(".env", "x") as f:
        for name in (
            "POSTGRES_PASSWORD",
            "SECRET",
            "DEMO_PASSWORD",
            "METRICS_TOKEN",
            "STORAGE_PASSWORD",
        ):
            print(name + "=" + secrets.token_urlsafe(36), file=f)
        print("SMTP_HOST=127.0.0.1", file=f)
    print("Created .env. Keep it private.")
