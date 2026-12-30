"""Add durable conversation turns and backfill existing one-turn cases."""

from uuid import uuid4
from alembic import op
import sqlalchemy as sa

revision = "7b2f41a1c603"
down_revision = "f7d019aa8b52"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "case_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(32), sa.ForeignKey("support_cases.case_id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("provenance", sa.String(64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("draft_revision", sa.Integer(), nullable=True),
        sa.Column("workflow_result", sa.JSON(), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("request_fingerprint", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "idempotency_key", name="uq_case_message_request"),
    )
    op.create_index("ix_case_messages_case_id", "case_messages", ["case_id"])
    op.create_index("ix_case_messages_workspace_id", "case_messages", ["workspace_id"])
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT case_id, workspace_id, customer_message, draft_response, draft_revision, created_at FROM support_cases")).mappings()
    messages = sa.table("case_messages", *[sa.column(name) for name in ("id", "case_id", "workspace_id", "kind", "provenance", "content", "draft_revision", "workflow_result", "idempotency_key", "request_fingerprint", "created_at")])
    for row in rows:
        for kind, content, revision_number in (("CUSTOMER", row["customer_message"], None), ("AGENT_DRAFT", row["draft_response"], row["draft_revision"])):
            connection.execute(messages.insert().values(id=str(uuid4()), case_id=row["case_id"], workspace_id=row["workspace_id"], kind=kind, provenance="legacy_case_backfill", content=content, draft_revision=revision_number, workflow_result=None, idempotency_key=None, created_at=row["created_at"]))


def downgrade() -> None:
    op.drop_index("ix_case_messages_workspace_id", table_name="case_messages")
    op.drop_index("ix_case_messages_case_id", table_name="case_messages")
    op.drop_table("case_messages")
