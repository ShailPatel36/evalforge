"""proposals to turn a trace into a test case"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'case_proposals',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('trace_pk', sa.Uuid(), nullable=False),
        sa.Column('dataset_id', sa.Uuid(), nullable=False),
        sa.Column('body', postgresql.JSONB(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('proposed_by', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('decided_by', sa.Text(), nullable=True),
        sa.Column('decision_note', sa.Text(), nullable=False),
        sa.Column('version_id', sa.Uuid(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status in ('proposed', 'approved', 'rejected')", name=op.f('ck_case_proposals_status')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_case_proposals_project_id')),
        sa.ForeignKeyConstraint(['trace_pk'], ['traces.id'], name=op.f('fk_case_proposals_trace_pk')),
        sa.ForeignKeyConstraint(['dataset_id'], ['datasets.id'], name=op.f('fk_case_proposals_dataset_id')),
        sa.ForeignKeyConstraint(['version_id'], ['dataset_versions.id'], name=op.f('fk_case_proposals_version_id')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_case_proposals')),
    )
    op.create_index(op.f('ix_case_proposals_project_id'), 'case_proposals', ['project_id'])
    op.create_index(op.f('ix_case_proposals_dataset_id'), 'case_proposals', ['dataset_id'])


def downgrade() -> None:
    op.drop_table('case_proposals')
