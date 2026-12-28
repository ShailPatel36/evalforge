"""indexes for the newest-first lists"""

from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(op.f('ix_runs_project_id_created_at'), 'runs', ['project_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_traces_project_id_started_at'), 'traces', ['project_id', 'started_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_traces_project_id_started_at'), table_name='traces')
    op.drop_index(op.f('ix_runs_project_id_created_at'), table_name='runs')
