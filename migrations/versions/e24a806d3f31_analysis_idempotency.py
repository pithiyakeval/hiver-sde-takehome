"""Persist workspace analysis idempotency reservations."""

from alembic import op
import sqlalchemy as sa

revision = "e24a806d3f31"
down_revision = "d703c27a1b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analysis_requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(32), sa.ForeignKey("support_cases.case_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "request_key", name="uq_analysis_request_scope_key"),
    )


def downgrade() -> None:
    op.drop_table("analysis_requests")
