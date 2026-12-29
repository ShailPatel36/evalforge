"""stored hashes follow the rule that 1.0 and 1 are the same number"""

import hashlib
import json

import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

TABLES = [  # table, column with the hash, column with the hashed content
    ('experiment_configs', 'content_hash', 'body'),
    ('gate_policies', 'content_hash', 'body'),
    ('evaluator_versions', 'version', 'definition'),
]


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


def upgrade() -> None:
    conn = op.get_bind()
    for name, digest, content in TABLES:
        table = sa.table(name, sa.column('id', sa.Uuid()), sa.column('project_id', sa.Uuid()), sa.column('name'), sa.column('version'),
                         sa.column('created_at'), sa.column(digest), sa.column(content, sa.JSON()))
        rows = conn.execute(sa.select(table).order_by(table.c.created_at, table.c.version)).mappings().all()
        taken = {(r['project_id'], r['name'], r[digest]) for r in rows}
        for r in rows:
            new = _hash(r[content])
            # Two rows may now be the same content. The first gets the hash, and the other keeps its own.
            if (r['project_id'], r['name'], new) not in taken:
                taken.add((r['project_id'], r['name'], new))
                conn.execute(sa.update(table).where(table.c.id == r['id']).values({digest: new}))


def downgrade() -> None:
    pass  # an older version reads these hashes as well, it only writes them differently
