"""Integration checks with a fresh PostgreSQL schema per test."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.api import create_app
from app.models import engine
from worker import deliver


class Guards(unittest.TestCase):
    def setUp(self):
        schema = "probe_" + uuid4().hex
        self.db = engine()
        self.addCleanup(self.db.dispose)
        with self.db.begin() as c:
            c.execute(text(f"CREATE SCHEMA {schema}"))
            for table in ("tasks", "outbox_events", "history", "heartbeat"):
                c.execute(text(f"CREATE TABLE {schema}.{table} (LIKE public.{table} INCLUDING ALL)"))
        self.addCleanup(self.drop, schema)
        self.env = patch.dict(os.environ, PGOPTIONS="-csearch_path=" + schema)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.private = engine()
        self.addCleanup(self.private.dispose)
        with self.private.connect() as c:
            self.assertEqual(c.scalar(text("SELECT current_schema()")), schema)
        self.sessions = sessionmaker(self.private)
        self.app = create_app()
        self.alice = ("alice", os.environ["ALICE_PASSWORD"])
        self.bob = ("bob", os.environ["BOB_PASSWORD"])

    def drop(self, schema):
        with self.db.begin() as c:
            c.execute(text(f"DROP SCHEMA {schema} CASCADE"))

    def call(self, path, status, method="GET", body=None, user="alice", version=None):
        headers = {} if version is None else {"If-Match": f'"{version}"'}
        auth = {"alice": self.alice, "bob": self.bob, "wrong": ("alice", "wrong"), None: None}
        res = self.app.test_client().open("/api/" + path, method=method, json=body,
                                          auth=auth[user], headers=headers)
        self.assertEqual(res.status_code, status, path)
        return res.get_json(silent=True)

    def create(self):
        return "tasks/" + self.call("tasks", 201, "POST", {"title": "alpha"})["id"]

    def test_auth(self):
        self.call("tasks", 200)
        for route in ["tasks", "statistics", "history", "worker"]:
            self.call(route, 401, user="wrong")
            self.call(route, 401, user=None)
        self.call("tasks", 401, "POST", {"title": "x"}, user=None)

    def test_operator(self):
        deliver(self.sessions)
        self.call("worker", 200)
        self.call("worker", 403, user="bob")

    def test_detail(self):
        path = self.create()
        for method in ["GET", "PATCH", "DELETE"]:
            self.call(path, 404, method, {"title": "beta"} if method == "PATCH" else None,
                      "bob", 1)
        self.assertEqual(self.call(path, 200)["title"], "alpha")

    def test_list(self):
        self.create()
        for route in ("tasks", "tasks?q=alpha"):
            self.assertEqual(self.call(route, 200, user="bob")["total"], 0)

    def test_stats(self):
        self.create()
        self.assertEqual(self.call("statistics", 200, user="bob")["total"], 0)

    def test_journal(self):
        path = self.create()
        for total in (1, 2):
            deliver(self.sessions)
            for route in ("history", path + "/history"):
                self.assertEqual(len(self.call(route, 200)["items"]), total)
                self.assertEqual(self.call(route, 200, user="bob")["total"], 0)
            if total == 1:
                self.call(path, 204, "DELETE", version=1)

    def test_input(self):
        for body in [{"title": " "}, {"title": "x", "owner": "bob"},
                     {"title": "x", "due_date": "2027-02-29"}, {"title": "x", "status": "xx"}]:
            self.call("tasks", 422, "POST", body)
        self.call("tasks?page=0", 422)
        self.assertEqual(self.call("tasks", 200)["total"], 0)

    def test_version(self):
        path = self.create()
        self.call(path, 200, "PATCH", {"title": "one"}, version=1)
        self.call(path, 412, "PATCH", {"title": "two"}, version=1)
        self.call(path, 412, "DELETE", version=1)
        self.assertEqual(self.call(path, 200)["title"], "one")

    def test_required(self):
        self.call(self.create(), 428, "DELETE")

    def test_race(self):
        path = self.create()

        def change(title):
            r = self.app.test_client().patch("/api/" + path, json={"title": title},
                                              auth=self.alice, headers={"If-Match": '"1"'})
            return r.status_code, title
        with ThreadPoolExecutor(2) as pool:
            result = sorted(pool.map(change, ("left", "right")))
        print("race", result)
        self.assertEqual([x[0] for x in result], [200, 412])
        self.assertEqual(self.call(path, 200)["title"], result[0][1])

    def test_pages(self):
        self.create()
        second = self.call("tasks", 201, "POST", {"title": "beta", "status": "done"})
        self.assertEqual(self.call("tasks?per_page=1", 200)["items"][0], second)
        self.assertEqual(self.call("tasks?per_page=1&page=2", 200)["items"][0]["title"], "alpha")
        self.assertEqual(self.call("tasks?q=ET&status=done", 200)["items"], [second])
        self.assertEqual(self.call("statistics", 200), dict(total=2, done=1, new=1, in_progress=0))

    def test_atomic(self):
        with self.private.begin() as c:
            c.execute(text("ALTER TABLE outbox_events ADD CHECK (action <> 'created')"))
        self.call("tasks", 503, "POST", {"title": "rollback"})
        self.assertEqual(self.call("tasks", 200)["total"], 0)

    def test_replay(self):
        self.create()
        self.assertEqual(deliver(self.sessions), 1)
        first = self.call("history", 200)["items"]
        self.assertEqual(first[0]["changes"]["title"], [None, "alpha"])
        with self.private.begin() as c:
            c.execute(text("UPDATE outbox_events SET sent_at=NULL"))
        self.assertEqual(deliver(self.sessions), 1)
        with self.private.begin() as c:
            count = c.scalar(text("SELECT count(*) FROM history"))
            print("deliveries=2, history rows=", count)
            self.assertEqual(count, 1)
        self.assertEqual(self.call("history", 200)["items"], first)

    def test_alarm(self):
        deliver(self.sessions)
        self.call("worker", 200)
        with self.private.begin() as c:
            c.execute(text("UPDATE heartbeat SET seen=now()-interval '10 seconds'"))
        self.call("worker", 503)

    def test_age(self):
        self.create()
        with self.private.begin() as c:
            c.execute(text("INSERT INTO heartbeat VALUES(1, now())"))
            c.execute(text("UPDATE outbox_events SET created_at=now()-interval '31 seconds'"))
        self.assertEqual(self.call("worker", 503)["pending"], 1)

    def test_ready(self):
        with self.private.begin() as c:
            c.execute(text("DROP TABLE outbox_events"))
        self.assertEqual(self.app.test_client().get("/health").status_code, 503)

    def test_pending(self):
        path = self.create()
        journal = self.call(path + "/history", 200)
        self.assertEqual(journal["pending"], 1)
        self.assertEqual(journal["items"], [])

    def test_retry(self):
        from sqlalchemy.exc import IntegrityError
        self.create()
        with self.private.begin() as c:
            c.execute(text("ALTER TABLE history ADD CONSTRAINT forced CHECK (false)"))
        with self.assertRaises(IntegrityError):
            deliver(self.sessions)
        with self.private.begin() as c:
            self.assertEqual(c.scalar(text("SELECT count(*) FROM outbox_events WHERE sent_at IS NULL")), 1)
            c.execute(text("ALTER TABLE history DROP CONSTRAINT forced"))
        self.assertEqual(deliver(self.sessions), 1)
        self.assertEqual(len(self.call("history", 200)["items"]), 1)
