"""Materialize field changes and acknowledge the batch in one transaction."""
import json
import sys
import time

from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.models import Event, History, engine, utcnow


def deliver(sessions):
    with sessions.begin() as db:
        rows = db.scalars(select(Event).where(Event.sent_at.is_(None))
                          .order_by(Event.created_at, Event.id).limit(50)
                          .with_for_update(skip_locked=True)).all()
        for row in rows:
            before = row.payload.get("before", {})
            after = row.payload.get("after", {})
            changes = {k: [before.get(k), after.get(k)]
                       for k in ("title", "description", "status", "due_date")
                       if before.get(k) != after.get(k)}
            db.merge(History(event_id=row.id, changes=changes))
            row.sent_at = utcnow()
        db.execute(text("""INSERT INTO heartbeat VALUES (1, clock_timestamp())
                        ON CONFLICT (id) DO UPDATE SET seen=excluded.seen"""))
    return len(rows)


def main():
    sessions = sessionmaker(engine())
    if sys.argv[1:] == ["check"]:
        with sessions() as db:
            ok = db.scalar(text("SELECT seen > now()-interval '5 seconds' FROM heartbeat WHERE id=1"))
            sys.exit(0 if ok else 1)
    delay = 1
    while True:
        try:
            count = deliver(sessions)
            delay = 1
            if count:
                print(json.dumps({"processed": count}))
            else:
                time.sleep(1)
        except Exception as error:
            print(json.dumps({"worker_error": type(error).__name__, "retry_seconds": delay}))
            time.sleep(delay)
            delay = min(delay * 2, 8)


if __name__ == "__main__":
    main()
