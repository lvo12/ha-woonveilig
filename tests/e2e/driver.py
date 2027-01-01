"""Drive a fresh Home Assistant over its API and check what the integration does.

Run by run.sh, one phase at a time: setup, closed, recovered, alarm. Exits non-zero when a
check fails.
"""

import asyncio
from collections.abc import Awaitable, Callable
import json
from pathlib import Path
import sys
from typing import Any

import aiohttp

HA = "http://ha:8123"
GATEWAY = "http://gateway"
STATE = Path("/work/state.json")
LOGIN = {"username": "admin", "password": "demo"}
# 14 devices x (battery, connectivity, tamper, signal) + 11 detector states
# + 4 gateway sensors + faults + last event + alarm panel.
ENTITIES = 74
TIMEOUT = 120


class CheckFailed(Exception):
    """A check of the end-to-end test failed."""


def check(condition: bool, what: str) -> None:
    """Fail the test unless the condition holds."""
    if not condition:
        raise CheckFailed(what)
    print(f"  ok: {what}", flush=True)


class HomeAssistant:
    """A logged-in API client."""

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        """Use the session with this access token."""
        self.session = session
        self.token = token
        self.headers = {"Authorization": f"Bearer {token}"}

    async def call(self, method: str, path: str, body: Any = None) -> Any:
        """Call the REST API and return the decoded answer."""
        async with self.session.request(
            method, f"{HA}{path}", json=body, headers=self.headers
        ) as resp:
            text = await resp.text()
            if resp.status >= 400:
                raise CheckFailed(f"{method} {path}: HTTP {resp.status} {text[:300]}")
            return json.loads(text) if text else None

    async def ws(self, *commands: dict[str, Any]) -> list[Any]:
        """Send websocket commands and return their results."""
        async with self.session.ws_connect(f"{HA}/api/websocket") as sock:
            await sock.receive_json()
            await sock.send_json(
                {"type": "auth", "access_token": self.headers["Authorization"][7:]}
            )
            if (await sock.receive_json())["type"] != "auth_ok":
                raise CheckFailed("websocket login")
            results = []
            for number, command in enumerate(commands, 1):
                await sock.send_json({"id": number, **command})
                while (msg := await sock.receive_json()).get("id") != number:
                    pass
                results.append(msg.get("result"))
            return results

    async def snapshot(self) -> dict[str, Any]:
        """Return the integration's entities, devices, states and repair issues."""
        entities, devices, issues = await self.ws(
            {"type": "config/entity_registry/list"},
            {"type": "config/device_registry/list"},
            {"type": "repairs/list_issues"},
        )
        states = {s["entity_id"]: s for s in await self.call("GET", "/api/states")}
        ours = [e for e in entities if e["platform"] == "woonveilig"]
        devs = [d for d in devices if any(i[0] == "woonveilig" for i in d["identifiers"])]
        gateway = next((d for d in devs if d.get("model") == "HSGW-MAX"), None)
        panel = next(e["entity_id"] for e in ours if e["entity_id"].startswith("alarm_control"))
        return {
            "entities": len(ours),
            "devices": len(devs),
            "linked": sum(1 for d in devs if gateway and d.get("via_device_id") == gateway["id"]),
            "panel": panel,
            "panel_state": states.get(panel, {}).get("state"),
            "issues": [
                i["translation_key"] for i in issues["issues"] if i["domain"] == "woonveilig"
            ],
        }


async def wait_for(what: str, probe: Callable[[], Awaitable[bool]]) -> None:
    """Wait until the probe returns True."""
    for _ in range(TIMEOUT // 5):
        if await probe():
            print(f"  ok: {what}", flush=True)
            return
        await asyncio.sleep(5)
    raise CheckFailed(f"timed out waiting: {what}")


async def login(session: aiohttp.ClientSession) -> HomeAssistant:
    """Create the owner account of a fresh Home Assistant and log in."""
    for _ in range(90):
        try:
            async with session.get(f"{HA}/api/onboarding") as resp:
                if resp.status == 200:
                    break
        except aiohttp.ClientError:
            pass
        await asyncio.sleep(2)
    else:
        raise CheckFailed("Home Assistant did not start")
    await asyncio.sleep(5)
    async with session.post(
        f"{HA}/api/onboarding/users",
        json={
            "client_id": f"{HA}/",
            "name": "Test",
            "username": "test",
            "password": "test-password-123",
            "language": "en",
        },
    ) as resp:
        code = (await resp.json())["auth_code"]
    async with session.post(
        f"{HA}/auth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": f"{HA}/",
        },
    ) as resp:
        token = (await resp.json())["access_token"]
    return HomeAssistant(session, token)


async def phase_setup(session: aiohttp.ClientSession) -> str:
    """Log in, add the integration and the blueprint; return the access token."""
    ha = await login(session)
    print("setup flows:", flush=True)
    expected = [
        ("gateway:8080", "closed port", {"base": "local_access_closed"}),
        ("gateway:81", "empty reply", {"base": "local_access_closed"}),
        ("192.0.2.1", "unreachable address", {"base": "cannot_connect"}),
        ("gateway", "working gateway", None),
    ]
    for host, label, errors in expected:
        flow = await ha.call("POST", "/api/config/config_entries/flow", {"handler": "woonveilig"})
        result = await ha.call(
            "POST", f"/api/config/config_entries/flow/{flow['flow_id']}", {"host": host, **LOGIN}
        )
        if errors:
            check(result.get("errors") == errors, f"{label}: {errors['base']}")
            await ha.call("DELETE", f"/api/config/config_entries/flow/{flow['flow_id']}")
        else:
            check(result.get("type") == "create_entry", f"{label}: entry created")
            entry_id = result["result"]["entry_id"]

    # Poll every 10 seconds, so the checks below don't take long.
    flow = await ha.call("POST", "/api/config/config_entries/options/flow", {"handler": entry_id})
    result = await ha.call(
        "POST", f"/api/config/config_entries/options/flow/{flow['flow_id']}", {"scan_interval": 10}
    )
    check(result.get("type") == "create_entry", "options: update interval 10 s")

    async def loaded() -> bool:
        snap = await ha.snapshot()
        return snap["entities"] == ENTITIES and snap["panel_state"] == "disarmed"

    await wait_for(f"{ENTITIES} entities, alarm panel disarmed", loaded)
    snap = await ha.snapshot()
    check(snap["devices"] == 15, "15 devices: the gateway and 14 wireless devices")
    check(snap["linked"] == 14, "all 14 wireless devices name the gateway as their hub")
    for service, state in (
        ("alarm_arm_home", "armed_home"),
        ("alarm_arm_away", "armed_away"),
        ("alarm_disarm", "disarmed"),
    ):
        await ha.call(
            "POST", f"/api/services/alarm_control_panel/{service}", {"entity_id": snap["panel"]}
        )
        check((await ha.snapshot())["panel_state"] == state, f"{service}: panel {state}")

    # A phone with the Home Assistant app, whose push service is the pretend gateway.
    await ha.call(
        "POST",
        "/api/mobile_app/registrations",
        {
            "app_id": "io.robbie.HomeAssistant",
            "app_name": "Home Assistant",
            "app_version": "2026.1",
            "device_id": "e2e-phone",
            "device_name": "E2E phone",
            "manufacturer": "Apple",
            "model": "iPhone",
            "os_name": "iOS",
            "os_version": "26.0",
            "supports_encryption": False,
            "app_data": {"push_token": "e2e-token", "push_url": f"{GATEWAY}/push"},
        },
    )
    devices = (await ha.ws({"type": "config/device_registry/list"}))[0]
    phone = next(d["id"] for d in devices if d.get("name") == "E2E phone")
    await ha.call(
        "POST",
        "/api/config/automation/config/e2e_alarm",
        {
            "id": "e2e_alarm",
            "alias": "E2E alarm notification",
            "use_blueprint": {
                "path": "lvo12/woonveilig_alarm_notification.yaml",
                "input": {"alarm_panel": snap["panel"], "phone": phone},
            },
        },
    )

    async def automation_on() -> bool:
        states = {s["entity_id"]: s["state"] for s in await ha.call("GET", "/api/states")}
        return states.get("automation.e2e_alarm_notification") == "on"

    await wait_for("automation from the blueprint is on", automation_on)
    return ha.token


async def phase_closed(ha: HomeAssistant) -> None:
    async def closed() -> bool:
        snap = await ha.snapshot()
        return snap["panel_state"] == "unavailable" and snap["issues"] == ["local_access_closed"]

    await wait_for("web interface off: panel unavailable, repair issue raised", closed)


async def phase_recovered(ha: HomeAssistant) -> None:
    async def recovered() -> bool:
        snap = await ha.snapshot()
        return snap["panel_state"] == "disarmed" and not snap["issues"]

    await wait_for("web interface on again: panel disarmed, repair issue gone", recovered)


async def phase_alarm(ha: HomeAssistant) -> None:
    session = ha.session
    async with session.get(f"{GATEWAY}/test/alarm?on=1") as resp:
        check(resp.status == 200, "alarm flag set on the gateway")

    async def triggered() -> bool:
        return (await ha.snapshot())["panel_state"] == "triggered"

    await wait_for("alarm panel triggered", triggered)
    pushes: list[dict[str, Any]] = []

    async def pushed() -> bool:
        async with session.get(f"{GATEWAY}/test/push") as resp:
            pushes[:] = await resp.json()
        return bool(pushes)

    await wait_for("the phone got a notification", pushed)
    push = pushes[0]
    check(len(pushes) == 1, "exactly one notification")
    check(push.get("title") == "Alarm!", "title: Alarm!")
    check(push.get("message", "").startswith("The alarm went off."), "message: The alarm went off.")
    check(
        "Burglar Alarm" in push["message"] and "Front door" in push["message"],
        f"message names the event: {push['message']!r}",
    )
    data = push.get("data", {})
    check(data.get("push", {}).get("interruption-level") == "critical", "iPhone: critical alert")
    check(data.get("channel") == "alarm_stream", "Android: alarm channel")


PHASES = {
    "closed": phase_closed,
    "recovered": phase_recovered,
    "alarm": phase_alarm,
}


async def run(phase: str, token: str | None) -> str | None:
    """Run one phase; setup returns the access token for the later phases."""
    async with aiohttp.ClientSession() as session:
        if phase == "setup":
            return await phase_setup(session)
        await PHASES[phase](HomeAssistant(session, token or ""))
        return None


def main() -> None:
    """Run the phase named on the command line, keeping the access token in STATE."""
    phase = sys.argv[1]
    token = None if phase == "setup" else json.loads(STATE.read_text())["token"]
    new_token = asyncio.run(run(phase, token))
    if new_token:
        STATE.write_text(json.dumps({"token": new_token}))


try:
    main()
except CheckFailed as err:
    print(f"FAILED: {err}", flush=True)
    sys.exit(1)
