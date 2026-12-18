from alembic import context
from backend.db import engine, md

with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=md, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
