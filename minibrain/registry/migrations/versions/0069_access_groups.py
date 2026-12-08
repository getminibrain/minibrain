import sqlalchemy as sa
from alembic import op

revision = "0069"
down_revision = "0068"


def rename_source_key(old: str, new: str) -> None:
    bind = op.get_bind()
    indexes = sa.table("model_indexes", sa.column("model_id", sa.Integer()), sa.column("sources", sa.JSON()))
    for model_id, sources in bind.execute(sa.select(indexes.c.model_id, indexes.c.sources)).all():
        renamed = [{(new if key == old else key): value for key, value in source.items()} for source in sources or []]
        if renamed != sources:
            bind.execute(indexes.update().where(indexes.c.model_id == model_id).values(sources=renamed))


def upgrade() -> None:
    op.alter_column("api_keys", "document_labels", new_column_name="access_groups")
    op.alter_column("index_documents", "labels", new_column_name="access_groups")
    op.add_column("users", sa.Column("access_groups", sa.JSON(), nullable=True))
    rename_source_key("labels", "access_groups")


def downgrade() -> None:
    rename_source_key("access_groups", "labels")
    op.drop_column("users", "access_groups")
    op.alter_column("index_documents", "access_groups", new_column_name="labels")
    op.alter_column("api_keys", "access_groups", new_column_name="document_labels")
