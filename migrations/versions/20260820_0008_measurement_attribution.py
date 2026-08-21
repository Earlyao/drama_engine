"""add measurement attribution fields."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260820_0008"
down_revision: str | None = "20260819_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add extraction and popularity attribution fields."""

    op.add_column(
        "drama_source_signals", sa.Column("extraction_method", sa.String(100), nullable=True)
    )
    op.add_column(
        "drama_source_signals", sa.Column("extraction_weight", sa.Numeric(5, 2), nullable=True)
    )
    op.add_column(
        "drama_source_signals",
        sa.Column("measurement_type", sa.String(50), nullable=False, server_default="ESTIMATED"),
    )
    op.add_column(
        "drama_source_signals", sa.Column("popularity_value", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "drama_source_signals", sa.Column("popularity_attribution", sa.String(50), nullable=True)
    )
    op.add_column("drama_source_signals", sa.Column("popularity_reason", sa.Text(), nullable=True))
    op.add_column(
        "drama_hot_scores", sa.Column("extraction_weight", sa.Numeric(5, 2), nullable=True)
    )


def downgrade() -> None:
    """Remove extraction and popularity attribution fields."""

    op.drop_column("drama_hot_scores", "extraction_weight")
    op.drop_column("drama_source_signals", "popularity_reason")
    op.drop_column("drama_source_signals", "popularity_attribution")
    op.drop_column("drama_source_signals", "popularity_value")
    op.drop_column("drama_source_signals", "measurement_type")
    op.drop_column("drama_source_signals", "extraction_weight")
    op.drop_column("drama_source_signals", "extraction_method")
