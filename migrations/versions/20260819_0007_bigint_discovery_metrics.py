"""use bigint for discovery engagement metrics."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260819_0007"
down_revision: str | None = "20260819_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow large public platform counters."""

    for column in ("views", "likes", "comments", "shares"):
        op.alter_column(
            "drama_source_signals",
            column,
            existing_type=sa.Integer(),
            type_=sa.BigInteger(),
            existing_nullable=True,
        )


def downgrade() -> None:
    """Restore integer counters."""

    for column in ("views", "likes", "comments", "shares"):
        op.alter_column(
            "drama_source_signals",
            column,
            existing_type=sa.BigInteger(),
            type_=sa.Integer(),
            existing_nullable=True,
        )
