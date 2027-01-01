"""Run the original browser fixture via the local Firefox WebDriver."""
import json
import subprocess as sp
import time
import urllib.request


def request(path, data=None, method=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request("http://127.0.0.1:4444/session" + path, body,
                                 {"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.load(response)["value"]


def run():
    silent = dict(stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    with sp.Popen(["python3", "tests/browser_smoke.py"], **silent) as web, \
            sp.Popen(["geckodriver", "--port", "4444"], **silent) as driver:
        sid = None
        try:
            time.sleep(2)
            assert web.poll() is None and driver.poll() is None
            options = {"moz:firefoxOptions": {"args": ["-headless"]}}
            session = request("", {"capabilities": {"alwaysMatch": options}})
            sid = "/" + session["sessionId"]
            print(session["capabilities"]["browserVersion"])
            request(sid + "/url", {"url": "http://127.0.0.1:8722/"})
            for _ in range(40):
                time.sleep(.5)
                result = request(sid + "/execute/sync",
                                 {"script": "return document.body.innerText", "args": []})
                if "running" not in result:
                    break
            print(result)
            assert result.count("pass") == 2
        finally:
            try:
                if sid:
                    request(sid, method="DELETE")
            finally:
                web.terminate()
                driver.terminate()


if __name__ == "__main__":
    run()
