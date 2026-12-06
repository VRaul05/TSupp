"""Privacy consent on users and ARCO rights requests.

Revision ID: e4b1c2d3a5f6
Revises: c2a90610db15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e4b1c2d3a5f6"
down_revision: Union[str, Sequence[str], None] = "c2a90610db15"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("privacy_accepted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "arco_requests",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("folio", sa.String(20), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("right", sa.String(20), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("folio"),
    )
    op.create_index("ix_arco_requests_user_id", "arco_requests", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_arco_requests_user_id", table_name="arco_requests")
    op.drop_table("arco_requests")
    op.drop_column("users", "privacy_accepted_at")
