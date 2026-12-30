"""Persist reviewable agent workflow results."""

from alembic import op
import sqlalchemy as sa

revision = "f7d019aa8b52"
down_revision = "e24a806d3f31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("support_cases", sa.Column("workflow_result", sa.JSON(), nullable=True))
    op.add_column("support_cases", sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("support_cases", "draft_revision")
    op.drop_column("support_cases", "workflow_result")
