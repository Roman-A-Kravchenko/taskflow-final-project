"""Firefox smoke test on an empty, isolated Compose project."""
import os
import subprocess as sp
import time

from client import base, env, call
from ui import request


def verify(sid):
    def js(code):
        return request(sid + "/execute/sync", {"script": code, "args": []})

    def wait(label, condition):
        for _ in range(60):
            if js("return " + condition):
                print("PASS", label)
                return
            time.sleep(.2)
        print("state", js("return document.title"), js("return document.querySelector('#notice')?.textContent"))
        raise TimeoutError(label)

    address = base.replace("://", "://alice:" + env["ALICE_PASSWORD"] + "@")
    # Authenticate first, then load the UI without credentials in its base URL.
    request(sid + "/url", {"url": address + "/api/version"})
    request(sid + "/url", {"url": base})
    wait("login", "document.querySelector('#add') && document.querySelector('#notice').textContent.includes('пока')")
    js("document.querySelector('#add').click(); const form=document.querySelector('#taskform'); form.elements.title.value='Browser'; form.requestSubmit()")
    wait("create", "document.querySelector('article h3')?.textContent === 'Browser'")
    js("document.querySelector('.edit').click(); const form=document.querySelector('#taskform'); form.elements.description.value='check'; form.requestSubmit()")
    wait("patch", "document.querySelector('article p')?.textContent === 'check'")
    js("const s=document.querySelector('article select'); s.value='done'; s.dispatchEvent(new Event('change'))")
    wait("status", "document.querySelector('[data-filter=done] b').textContent === '1'")
    js("document.querySelector('.trash').click(); document.querySelector('#deleteform').requestSubmit()")
    wait("delete", "!document.querySelector('article')")
    js("document.querySelector('#allHistory').click()")
    wait("history", "document.querySelectorAll('#events section').length === 4")
    assert [i["action"] for i in call("history")["items"]] == ["deleted", "updated", "updated", "created"]


if __name__ == "__main__":
    assert os.environ["COMPOSE_PROJECT_NAME"].startswith("tfclean")
    assert call("history")["total"] == 0
    with sp.Popen(["geckodriver", "--port", "4444"], stdout=sp.DEVNULL, stderr=sp.DEVNULL) as driver:
        sid = None
        try:
            time.sleep(2)
            assert driver.poll() is None
            options = {"moz:firefoxOptions": {"args": ["-headless"],
                       "prefs": {"network.http.phishy-userpass-length": 255}}}
            session = request("", {"capabilities": {"alwaysMatch": options}})
            sid = "/" + session["sessionId"]
            print(session["capabilities"]["browserVersion"])
            verify(sid)
        finally:
            try:
                if sid:
                    request(sid, method="DELETE")
            finally:
                driver.terminate()
