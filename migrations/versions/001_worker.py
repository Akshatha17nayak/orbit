"""Adopt existing installations without resetting their projects or scans."""
from alembic import op
import sqlalchemy as sa

revision = "001_worker"
down_revision = None


def upgrade():
    from server.models import Base
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)
    for table, column in (
        ("bugs", sa.Column("complexity", sa.String(), nullable=False, server_default="unknown")),
        ("pull_requests", sa.Column("verified_digest", sa.String(), nullable=True)),
    ):
        if column.name not in {item["name"] for item in sa.inspect(bind).get_columns(table)}:
            op.add_column(table, column)


def downgrade():
    raise RuntimeError("Restore the pre-upgrade snapshot to preserve review and task history")
