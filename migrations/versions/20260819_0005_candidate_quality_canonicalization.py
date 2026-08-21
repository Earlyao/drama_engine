"""add candidate quality and canonical title fields."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260819_0005"
down_revision: str | None = "20260818_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add raw/canonical title and candidate quality fields."""

    op.add_column("drama_candidates", sa.Column("raw_title", sa.Text(), nullable=True))
    op.add_column(
        "drama_candidates", sa.Column("canonical_title", sa.String(length=255), nullable=True)
    )
    op.add_column(
        "drama_candidates", sa.Column("candidate_quality", sa.Numeric(5, 2), nullable=True)
    )
    op.execute(
        "UPDATE drama_candidates SET canonical_title = normalized_title "
        "WHERE canonical_title IS NULL"
    )
    op.execute("UPDATE drama_candidates SET raw_title = title WHERE raw_title IS NULL")
    op.create_index("ix_drama_candidates_canonical_title", "drama_candidates", ["canonical_title"])


def downgrade() -> None:
    """Remove raw/canonical title and candidate quality fields."""

    op.drop_index("ix_drama_candidates_canonical_title", table_name="drama_candidates")
    op.drop_column("drama_candidates", "candidate_quality")
    op.drop_column("drama_candidates", "canonical_title")
    op.drop_column("drama_candidates", "raw_title")
