from alembic import context

import evalforge.models  # noqa: F401  (registers the tables)
from evalforge.db import Base, get_engine

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
