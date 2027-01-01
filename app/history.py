from flask import request, g
from sqlalchemy import select, func, text
from app.domain import pagination
from app.models import Event, History


def register(app, sessions):
    @app.get("/api/history")
    @app.get("/api/tasks/<uuid:task_id>/history")
    def history(task_id=None):
        page, size = pagination(request.args)
        size = min(size, 10)
        stmt = select(Event, History).outerjoin(History, History.event_id == Event.id)
        stmt = stmt.where(Event.owner == g.owner)
        if task_id is not None:
            stmt = stmt.where(Event.task_id == task_id)
        with sessions() as db:
            total = db.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = db.execute(stmt.order_by(Event.created_at.desc(), Event.id.desc())
                              .offset((page-1)*size).limit(size)).all()
            items = [dict(event_id=str(e.id), task_id=str(e.task_id), action=e.action,
                          payload=e.payload, changes=h.changes, created_at=e.created_at.isoformat())
                     for e, h in rows if h is not None]
        return dict(total=total, page=page, per_page=size, pending=len(rows)-len(items), items=items)

    @app.get("/api/worker")
    def worker():
        with sessions() as db:
            state = dict(db.execute(text("""
                SELECT count(*) AS pending,
                    coalesce(extract(epoch from now()-min(created_at)),0)::float AS oldest_s,
                    (SELECT extract(epoch from now()-seen)::float FROM heartbeat WHERE id=1) AS lag_s
                FROM outbox_events WHERE sent_at IS NULL
            """)).mappings().one())
        ok = state["lag_s"] is not None and state["lag_s"] <= 5 and state["oldest_s"] <= 30
        return dict(state, healthy=ok), 200 if ok else 503
