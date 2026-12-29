"""Generate local credentials without replacing existing values."""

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
            "GRAFANA_PASSWORD",
        ):
            print(name + "=" + secrets.token_urlsafe(36), file=f)
        print("SMTP_HOST=127.0.0.1", file=f)
    print("Created .env. Keep it private.")
elif not any(
    line.partition("=")[0].strip() == "GRAFANA_PASSWORD"
    for line in Path(".env").read_text(encoding="utf-8").splitlines()
):
    with open(".env", "a", encoding="utf-8") as f:
        print("\nGRAFANA_PASSWORD=" + secrets.token_urlsafe(36), file=f)
    print("Added a separate password for new Grafana installations.")
