"""A pretend gateway for the end-to-end test: the test fixtures behind HTTP basic auth.

It also stands in for the push service of the Home Assistant app, and has two test hooks:
``/test/alarm`` sets the alarm flag, ``/test/push`` lists the notifications it received.
"""

import base64
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIXTURES = Path("/fixtures")
AUTH = "Basic " + base64.b64encode(b"admin:demo").decode()
FILES = {
    "deviceListGet": "device_list.json",
    "panelCondGet": "panel_condition.json",
    "panelStatusGet": "panel_status.json",
    "logsGet": "logs.json",
    "welcomeGet": "welcome.json",
    "panelFaultGet": "faults.json",
}
DATA = {name: json.loads((FIXTURES / f).read_text()) for name, f in FILES.items()}
# As an HSGW-MAX numbers the modes and names them in panelCondGet.
MODES = {"0": "Disarm", "1": "Full Arm", "2": "Home Arm 1"}
PUSHES: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    """Answers like the gateway, plus the push service and the test hooks."""

    def do_GET(self):
        """Answer a gateway page or a test hook."""
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/test/push":
            return self.reply(200, json.dumps(PUSHES))
        if url.path == "/test/alarm":
            DATA["panelStatusGet"]["a1"]["alarm"] = query.get("on", ["1"])[0]
            DATA["logsGet"]["logrows"].insert(
                0,
                {
                    **DATA["logsGet"]["logrows"][0],
                    "log_time": datetime.now().strftime("%Y/%m/%d %H:%M:%S"),
                    "action": "Burglar Alarm",
                    "source": "Zone3(Front door)",
                    "device_type": "Door Contact",
                },
            )
            return self.reply(200, "{}")
        if self.headers.get("Authorization") != AUTH:
            return self.reply(401, "Access Denied")
        action = url.path.removeprefix("/action/")
        if action == "panelCondPost":
            area, mode = query.get("area", ["1"])[0], query.get("mode", ["0"])[0]
            DATA["panelCondGet"]["updates"][f"mode_a{area}"] = MODES.get(mode, "Disarm")
            return self.reply(200, '{"result" : 1}')
        if action in DATA:
            return self.reply(200, json.dumps(DATA[action]))
        return self.reply(404, "Not Found")

    def do_POST(self):
        """Receive a notification for the phone."""
        if urlparse(self.path).path != "/push":
            return self.reply(404, "Not Found")
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        PUSHES.append(json.loads(body))
        return self.reply(201, "{}")

    def reply(self, status, body):
        """Send a JSON answer."""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        """Stay quiet."""


ThreadingHTTPServer(("0.0.0.0", 80), Handler).serve_forever()
