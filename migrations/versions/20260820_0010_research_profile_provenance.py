"""add research profile field provenance."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260820_0010"
down_revision: str | None = "20260820_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    """Add profile field-to-evidence provenance mapping."""

    op.add_column(
        "research_profiles",
        sa.Column("field_evidence_ids", _json_type(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    """Remove profile field-to-evidence provenance mapping."""

    op.drop_column("research_profiles", "field_evidence_ids")
