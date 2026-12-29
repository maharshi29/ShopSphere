"""Initial schema. Individual statements keep asyncpg prepared queries portable."""

import re
from pathlib import Path

from alembic import op

revision = "001"
down_revision = None
schema = Path(__file__).with_suffix(".sql").read_text()


def upgrade():
    for sql in schema.split(";"):
        if sql.strip():
            op.execute(sql)


def downgrade():
    for name in reversed(re.findall(r"CREATE TABLE (\w+)", schema)):
        op.drop_table(name)
