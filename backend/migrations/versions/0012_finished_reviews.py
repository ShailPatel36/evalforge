"""how the answers of a review were chosen, and when it was finished"""

import sqlalchemy as sa
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Empty for reviews that exist already: how their answers were chosen was not stored.
    op.add_column('review_sets', sa.Column('selection', sa.Text(), nullable=True))
    op.add_column('review_sets', sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f('ck_review_sets_selection'), 'review_sets', "selection in ('all', 'failed', 'disputed')"
    )


def downgrade() -> None:
    op.drop_column('review_sets', 'finished_at')
    op.drop_column('review_sets', 'selection')
