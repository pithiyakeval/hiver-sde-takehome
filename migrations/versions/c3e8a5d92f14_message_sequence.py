"""Give conversation messages an explicit order within each case.

A customer turn and its draft are written in one transaction with one timestamp,
so ordering by time alone is ambiguous.
"""

from alembic import op
import sqlalchemy as sa

revision = "c3e8a5d92f14"
down_revision = "7b2f41a1c603"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("case_messages", sa.Column("sequence", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("case_messages", sa.Column("actor", sa.String(64), nullable=True))
    connection = op.get_bind()
    rows = connection.execute(sa.text(
        "SELECT id, case_id FROM case_messages ORDER BY case_id, created_at, "
        "CASE kind WHEN 'CUSTOMER' THEN 0 WHEN 'AGENT_DRAFT' THEN 1 ELSE 2 END, id"
    )).all()
    previous, position = None, 0
    for message_id, case_id in rows:
        position = position + 1 if case_id == previous else 1
        previous = case_id
        connection.execute(sa.text("UPDATE case_messages SET sequence = :position WHERE id = :id"), {"position": position, "id": message_id})
    op.create_index("uq_case_messages_case_sequence", "case_messages", ["case_id", "sequence"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_case_messages_case_sequence", table_name="case_messages")
    op.drop_column("case_messages", "actor")
    op.drop_column("case_messages", "sequence")
