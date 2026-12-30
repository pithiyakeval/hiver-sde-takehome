"""Add a workspace boundary to persisted support cases.

Existing local records are assigned to the demo workspace. A production
deployment must review this mapping before upgrading a database with users.
"""

from alembic import op
import sqlalchemy as sa

revision = "d703c27a1b20"
down_revision = "ca0199fd16e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("support_cases", sa.Column("workspace_id", sa.String(64), nullable=True))
    op.execute("UPDATE support_cases SET workspace_id = 'demo' WHERE workspace_id IS NULL")
    with op.batch_alter_table("support_cases") as batch:
        batch.alter_column("workspace_id", existing_type=sa.String(64), nullable=False)
        batch.create_index("ix_support_cases_workspace_id", ["workspace_id"])


def downgrade() -> None:
    with op.batch_alter_table("support_cases") as batch:
        batch.drop_index("ix_support_cases_workspace_id")
        batch.drop_column("workspace_id")
