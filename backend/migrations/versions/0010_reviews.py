"""reviews of answers by people, and overrides of single results"""

import hashlib
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

BATCH = 500


def _plain(value):
    # A copy of evalforge.hashing as it was at this version, so later changes there cannot alter this step.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return [_plain(v) for v in value] if isinstance(value, list) else value


def _hash(value):
    text = json.dumps(_plain(value), sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _fill_hashes(conn):
    cases = sa.table('run_cases', sa.column('id', sa.Uuid()), sa.column('case_pk', sa.Uuid()), sa.column('status'),
                     sa.column('output'), sa.column('response', postgresql.JSONB()), sa.column('answer_hash'))
    waiting = sa.select(cases).where(cases.c.status == 'succeeded', cases.c.answer_hash.is_(None)).limit(BATCH)
    while rows := conn.execute(waiting).mappings().all():
        for r in rows:
            reply = r['response'] or {}
            new = _hash([str(r['case_pk']), r['output'], reply.get('retrieved', []), reply.get('tool_calls', [])])
            conn.execute(sa.update(cases).where(cases.c.id == r['id']).values(answer_hash=new))


def _owned(name, *columns):
    op.create_table(
        name,
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        *columns,
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f(f'fk_{name}_project_id')),
        sa.PrimaryKeyConstraint('id', name=op.f(f'pk_{name}')),
    )
    op.create_index(op.f(f'ix_{name}_project_id'), name, ['project_id'])


def upgrade() -> None:
    op.add_column('run_cases', sa.Column('answer_hash', sa.Text(), nullable=True))
    _fill_hashes(op.get_bind())
    op.create_index(op.f('ix_run_cases_answer_hash'), 'run_cases', ['answer_hash'])
    _owned(
        'review_sets',
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('questions', postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column('reviewers', postgresql.ARRAY(sa.Text()), nullable=False),
        sa.UniqueConstraint('project_id', 'name', name=op.f('uq_review_sets_project_id_name')),
    )
    _owned(
        'review_items',
        sa.Column('set_id', sa.Uuid(), nullable=False),
        sa.Column('answer_hash', sa.Text(), nullable=False),
        sa.Column('run_case_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['set_id'], ['review_sets.id'], name=op.f('fk_review_items_set_id')),
        sa.ForeignKeyConstraint(['run_case_id'], ['run_cases.id'], name=op.f('fk_review_items_run_case_id')),
        sa.UniqueConstraint('set_id', 'answer_hash', name=op.f('uq_review_items_set_id_answer_hash')),
    )
    _owned(
        'review_ratings',
        sa.Column('item_id', sa.Uuid(), nullable=False),
        sa.Column('reviewer', sa.Text(), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('verdict', sa.Text(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('final', sa.Boolean(), nullable=False),
        sa.CheckConstraint("question in ('correctness', 'groundedness')", name=op.f('ck_review_ratings_question')),
        sa.CheckConstraint("verdict in ('pass', 'fail', 'unsure')", name=op.f('ck_review_ratings_verdict')),
        sa.ForeignKeyConstraint(['item_id'], ['review_items.id'], name=op.f('fk_review_ratings_item_id')),
    )
    op.create_index(op.f('ix_review_ratings_item_id'), 'review_ratings', ['item_id'])
    _owned(
        'result_overrides',
        sa.Column('evaluation_result_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('author', sa.Text(), nullable=False),
        sa.CheckConstraint("status in ('pass', 'fail')", name=op.f('ck_result_overrides_status')),
        sa.ForeignKeyConstraint(
            ['evaluation_result_id'],
            ['evaluation_results.id'],
            name=op.f('fk_result_overrides_evaluation_result_id'),
        ),
    )
    op.create_index(op.f('ix_result_overrides_evaluation_result_id'), 'result_overrides', ['evaluation_result_id'])


def downgrade() -> None:
    for table in ('result_overrides', 'review_ratings', 'review_items', 'review_sets'):
        op.drop_table(table)
    op.drop_index(op.f('ix_run_cases_answer_hash'), table_name='run_cases')
    op.drop_column('run_cases', 'answer_hash')
