"""Create support case, event, and retrieval tables.

Revision ID: bb3651646f94
Revises:
"""

from alembic import op
import sqlalchemy as sa

revision = "bb3651646f94"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Explicit snapshot: later ORM changes must not alter this revision.
    op.create_table(
        "support_cases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(32), nullable=False),
        sa.Column("customer_message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("intent", sa.String(64), nullable=False),
        sa.Column("intent_confidence", sa.Float(), nullable=False),
        sa.Column("classification_reason", sa.Text(), nullable=False),
        sa.Column("draft_response", sa.Text(), nullable=False),
        sa.Column("generation_model", sa.String(128), nullable=False),
        sa.Column("grounded", sa.Boolean(), nullable=False),
        sa.Column("should_escalate", sa.Boolean(), nullable=False),
        sa.Column("escalation_reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("intent_confidence >= 0.0 AND intent_confidence <= 1.0", name="ck_support_cases_intent_confidence"),
    )
    for column in ("status", "intent", "should_escalate", "created_at"):
        op.create_index(f"ix_support_cases_{column}", "support_cases", [column])
    op.create_index("ix_support_cases_case_id", "support_cases", ["case_id"], unique=True)

    op.create_table(
        "case_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(32), sa.ForeignKey("support_cases.case_id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for column in ("case_id", "event_type", "created_at"):
        op.create_index(f"ix_case_events_{column}", "case_events", [column])

    op.create_table(
        "case_retrievals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(32), sa.ForeignKey("support_cases.case_id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_text", sa.Text(), nullable=False),
        sa.Column("historical_response", sa.Text(), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("similarity >= 0.0 AND similarity <= 1.0", name="ck_case_retrievals_similarity"),
        sa.CheckConstraint("rank >= 1", name="ck_case_retrievals_rank"),
    )
    op.create_index("ix_case_retrievals_case_id", "case_retrievals", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_case_retrievals_case_id", table_name="case_retrievals")
    op.drop_table("case_retrievals")
    for column in ("case_id", "event_type", "created_at"):
        op.drop_index(f"ix_case_events_{column}", table_name="case_events")
    op.drop_table("case_events")
    for column in ("case_id", "status", "intent", "should_escalate", "created_at"):
        op.drop_index(f"ix_support_cases_{column}", table_name="support_cases")
    op.drop_table("support_cases")
