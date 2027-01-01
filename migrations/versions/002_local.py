"""Private tasks and durable history. Do not assign legacy data to a new user."""
from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
        ALTER TABLE tasks ADD COLUMN owner text NOT NULL,
                          ADD COLUMN version integer NOT NULL DEFAULT 1;
        ALTER TABLE outbox_events ADD COLUMN owner text NOT NULL;
        CREATE INDEX personal ON tasks(owner, created_at DESC, id DESC);
        CREATE INDEX journal ON outbox_events(owner, created_at DESC, id DESC);
        CREATE INDEX per_task ON outbox_events(task_id);
        CREATE TABLE history (
            event_id uuid PRIMARY KEY REFERENCES outbox_events(id),
            changes jsonb NOT NULL
        );
        CREATE TABLE heartbeat (id integer PRIMARY KEY, seen timestamptz NOT NULL);
    """)
