import sqlalchemy as sa
from alembic import op

revision = "0048"
down_revision = "0047"

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "engine_certificates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("serial", sa.String(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("pool", sa.String(), nullable=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("engine_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("issued_at", TIMESTAMP, nullable=False),
        sa.Column("expires_at", TIMESTAMP, nullable=False),
        sa.Column("revoked_at", TIMESTAMP, nullable=True),
        sa.Column("revoked_reason", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("serial"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_engine_certificates_name", "engine_certificates", ["name"])
    op.create_index("ix_engine_certificates_machine", "engine_certificates", ["pool", "host"])


def downgrade() -> None:
    op.drop_index("ix_engine_certificates_machine", table_name="engine_certificates")
    op.drop_index("ix_engine_certificates_name", table_name="engine_certificates")
    op.drop_table("engine_certificates")
