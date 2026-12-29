#!/usr/bin/env python3
"""Load a built plugin into an owned headless Hyprland session and smoke-test input.

Runs as an unprivileged user with XDG_RUNTIME_DIR set (qualify.py arranges it).
Load: Hyprland starts on the container's DRM device, `hyprctl plugin load`
must answer ok, and `hyprctl -j cua:status` must report a matching ABI, the
input v3 state and a ready transport.

Smoke: the window-targeted background input check from the Omarchy validation
record, reduced to native Wayland clients. A holder window keeps primary focus
while background-seat KEY input over cua-input-v3 types into a separate target
window and a background CLICK lands on a third; each application's own output
is the oracle (typed text, and the terminal's SGR mouse report), and primary
focus must not move.

Driver smoke (when --driver names a Cua Driver release tree): the released
`cua-driver` serves the same session with native Wayland on and is asked for
the four calls an agent starts with, against a fresh native window:
list_windows finds it, get_window_state returns a screenshot, click moves the
pointer to it, and type_text reaches the application, whose own output is again
the oracle. A failure here fails the build's smoke.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _env
from _env import EnvKey


@dataclass(frozen=True)
class WindowRef:
    address: str
    pid: int
    window_class: str

    def to_dict(self) -> dict[str, Any]:
        return {"address": self.address, "pid": self.pid, "class": self.window_class}


@dataclass(frozen=True)
class TranscriptExchange:
    request: str
    reply: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"request": self.request, "reply": self.reply}


@dataclass(frozen=True)
class DriverCallEntry:
    tool: str
    exit_code: int
    stderr: str
    reply: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "exit": self.exit_code,
            "stderr": self.stderr,
            "reply": self.reply,
        }


@dataclass
class DriverSmokeEvidence:
    window: dict[str, Any] | None = None
    screenshot_exit: int | None = None
    screenshot_png: tuple[int, int, int] | None = None
    typed: str | None = None
    cursor: dict[str, Any] | None = None
    error: str | None = None
    driver_log_tail: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.window is not None:
            out["window"] = self.window
        if self.screenshot_exit is not None:
            out["screenshot"] = {"exit": self.screenshot_exit, "png": self.screenshot_png}
        if self.typed is not None or self.window is not None:
            out["typed"] = self.typed
        if self.cursor is not None:
            out["cursor"] = self.cursor
        if self.error is not None:
            out["error"] = self.error
        if self.driver_log_tail is not None:
            out["driver_log_tail"] = self.driver_log_tail
        return out


@dataclass
class LoadOutcome:
    status: str = "fail"
    instance: dict[str, Any] | None = None
    checks: dict[str, bool] | None = None
    cua_status: dict[str, Any] | None = None
    reason: str | None = None
    compositor_log_tail: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status}
        if self.instance is not None:
            out["instance"] = self.instance
        if self.checks is not None:
            out["checks"] = self.checks
        if self.cua_status is not None:
            out["cua_status"] = self.cua_status
        if self.reason is not None:
            out["reason"] = self.reason
        if self.compositor_log_tail is not None:
            out["compositor_log_tail"] = self.compositor_log_tail
        return out


@dataclass
class SmokeOutcome:
    status: str = "unavailable"
    reason: str | None = "plugin did not load"
    payload: dict[str, Any] = field(default_factory=dict)
    compositor_log_tail: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status}
        if self.reason is not None:
            out["reason"] = self.reason
        if self.compositor_log_tail is not None:
            out["compositor_log_tail"] = self.compositor_log_tail
        out.update(self.payload)
        return out

TARGET_CLASS = "cua-requalify-target"
HOLDER_CLASS = "cua-requalify-holder"
CLICK_CLASS = "cua-requalify-click"
# evdev codes: c u a Enter.
KEYS = (46, 22, 30, 28)
TYPED = "cua"
DRIVER_CLASS = "cua-requalify-driver"
DRIVER_HOLDER_CLASS = "cua-requalify-driver-holder"
DRIVER_TEXT = "driver"
CONFIG = """hl.config({
  plugin = { cua = { enabled = true } },
  input = { kb_rules = "evdev", kb_model = "pc105", kb_layout = "us",
            kb_variant = "", kb_options = "", numlock_by_default = false },
  ecosystem = { no_update_news = true, no_donation_nag = true },
})
"""


def wait_for(check, timeout, what):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError, OSError) as error:
            last = error
        time.sleep(0.25)
    raise TimeoutError(f"{what} (last error: {last})" if last else what)


class Session:
    def __init__(self, out, binary="Hyprland"):
        self.out = out
        self.binary = binary
        self.process = None
        self.instance = None
        self.clients = []
        self.config = out / "hyprland.lua"
        self.config.write_text(CONFIG)
        self.log = (out / "compositor.log").open("a")

    def ctl(self, *args, timeout=10):
        assert self.instance is not None
        return subprocess.check_output(
            ["hyprctl", "-i", self.instance, *args],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        ).strip()

    def json(self, *args):
        return json.loads(self.ctl("-j", *args))

    def start(self):
        env = _env.child_env(
            remove=(EnvKey.HYPRLAND_INSTANCE_SIGNATURE, EnvKey.WAYLAND_DISPLAY)
        )
        process = subprocess.Popen([self.binary, "--config", str(self.config)], env=env,
                                   stdout=self.log, stderr=subprocess.STDOUT)
        self.process = process

        def instance():
            if process.poll() is not None:
                raise RuntimeError(f"Hyprland exited with {process.returncode}")
            listed = json.loads(
                subprocess.check_output(
                    ["hyprctl", "-j", "instances"],
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10,
                )
            )
            match = [i for i in listed if i["pid"] == process.pid]
            return match[0] if match else None

        info = wait_for(instance, 60, "Hyprland did not register an instance")
        self.instance, self.wayland = str(info["instance"]), str(info["wl_socket"])
        wait_for(lambda: self.json("version"), 30, "Hyprland did not answer hyprctl")
        if not wait_for_monitors(self, 10):
            self.ctl("output", "create", "headless", "CUA-REQUALIFY-1")
            wait_for(lambda: self.json("monitors"), 20, "no monitor after creating a headless output")
        return info

    def spawn(self, app_id, *command):
        assert self.wayland is not None and self.instance is not None
        env = _env.child_env(
            values={
                EnvKey.WAYLAND_DISPLAY: self.wayland,
                EnvKey.HYPRLAND_INSTANCE_SIGNATURE: self.instance,
            }
        )
        process = subprocess.Popen(["foot", f"--app-id={app_id}", "--", *command], env=env,
                                   stdout=self.log, stderr=subprocess.STDOUT)
        self.clients.append(process)

        def mapped():
            if process.poll() is not None:
                raise RuntimeError(f"{app_id} exited with {process.returncode}")
            found = [c for c in self.json("clients") if c.get("class") == app_id and c.get("mapped", True)]
            return found[0] if found else None

        return wait_for(mapped, 30, f"{app_id} window did not map")

    def stop(self):
        for process in self.clients:
            if process.poll() is None:
                process.terminate()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.log.close()


def wait_for_monitors(session, timeout):
    try:
        return wait_for(lambda: session.json("monitors"), timeout, "no monitors")
    except TimeoutError:
        return None


def load(session, module):
    answer = session.ctl("plugin", "load", str(module))
    if answer != "ok":
        raise RuntimeError(f"plugin load answered {answer!r}")
    session.ctl("reload")
    status = wait_for(lambda: (lambda s: s if s["transport"]["ready"] else None)(session.json("cua:status")),
                      30, "cua:status transport never became ready")
    checks = {
        "abi_match": status["abi"]["match"] is True,
        "input_v3_state": status.get("state") == "input_v3_candidate",
        "transport_ready": status["transport"]["ready"] is True,
        "compositor_epoch": status.get("compositor_epoch", 0) != 0,
        "keyboard_layout_independent": status.get("keyboard_layout_independent") is True,
    }
    return status, checks


class InputLane:
    """Minimal cua-input-v3 client (protocol/cua-input-v3.md)."""

    def __init__(self, path):
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.socket.settimeout(10)
        self.socket.connect(str(path))
        self.sequence = 0
        self.transcript = []

    def request(self, packet):
        self.socket.send(packet.encode())
        reply = json.loads(self.socket.recv(4096).decode())
        self.transcript.append(TranscriptExchange(request=packet, reply=reply).to_dict())
        return reply

    def target(self, client, capability=2):
        return self.request(f"TARGET {client['pid']} {client['address'].removeprefix('0x')} {capability}")

    def key(self, target, key, modifiers=0):
        self.sequence += 1
        return self.request(f"KEY {self.sequence} {target['target']} {target['revision']} {key} {modifiers}")

    def click(self, target, x, y, button=272, count=1):
        self.sequence += 1
        return self.request(f"CLICK {self.sequence} {target['target']} {target['revision']} {x} {y} {button} {count}")

    def close(self):
        self.socket.close()


def smoke(session):
    typed = session.out / "typed.txt"
    target = session.spawn(TARGET_CLASS, "sh", "-c", f'IFS= read -r line && printf %s "$line" > "{typed}"')
    # A terminal that asks for SGR mouse reports writes the click's escape sequence to its program:
    # the application's own output is the oracle for the background click, as typed text is for keys.
    clicked = session.out / "clicked.txt"
    clicker = session.spawn(CLICK_CLASS, "bash", "-c",
                            f'printf "\\033[?1000h\\033[?1006h"; IFS= read -r -d M report; printf %s "$report" > "{clicked}"')
    holder = session.spawn(HOLDER_CLASS, "sleep", "600")
    focused = wait_for(lambda: (lambda a: a if a.get("address") == holder["address"] else None)(session.json("activewindow")),
                       10, "the holder window did not take primary focus")
    time.sleep(1)  # Let the target's shell reach its read.
    path = Path(_env.require(EnvKey.XDG_RUNTIME_DIR)) / "hypr" / session.instance / "cua-input-v3.sock"
    lane = InputLane(path)
    checks, observations = {}, {}
    try:
        hello = lane.request("HELLO")
        checks["hello_protocol_3"] = hello.get("ok") is True and hello.get("protocol") == 3
        checks["claim"] = lane.request("CLAIM").get("ok") is True
        # Informational: the plugin refuses a target whose client holds the primary
        # seat's keyboard or pointer focus, but a headless seat has no keyboard or
        # pointer device, so Hyprland's active window need not hold either.
        refused = lane.target(holder)
        observations["focused_holder_target"] = refused
        delivered = []
        for key in KEYS:
            grant = lane.target(target)
            if not grant.get("ok"):
                raise RuntimeError(f"TARGET refused: {grant}")
            delivered.append(lane.key(grant, key))
        checks["keys_acknowledged"] = all(d.get("ok") and d.get("route") == "synthetic_events" for d in delivered)
        grant = lane.target(clicker, capability=1)
        observations["click_target"] = grant
        if not grant.get("ok"):
            raise RuntimeError(f"click TARGET refused: {grant}")
        reply = lane.click(grant, int(grant["width"]) // 2, int(grant["height"]) // 2)
        observations["click"] = reply
        checks["click_acknowledged"] = reply.get("ok") is True
    finally:
        lane.close()
    try:
        text = wait_for(lambda: typed.read_text() if typed.exists() else None, 10, "target wrote nothing")
    except TimeoutError:
        text = None
    checks["application_received_text"] = text == TYPED
    try:
        report = wait_for(lambda: clicked.read_text() if clicked.exists() else None, 10, "click target wrote nothing")
    except TimeoutError:
        report = None
    # SGR mouse report for the left button: ESC [ < 0 ; column ; row (then M, consumed as the delimiter).
    checks["application_received_click"] = bool(report and re.fullmatch(r"\x1b\[<0;[0-9]+;[0-9]+", report))
    checks["primary_focus_unchanged"] = session.json("activewindow").get("address") == focused["address"]
    target_ref = WindowRef(address=target["address"], pid=target["pid"], window_class=target["class"])
    holder_ref = WindowRef(address=holder["address"], pid=holder["pid"], window_class=holder["class"])
    return {"target": target_ref.to_dict(),
            "holder": holder_ref.to_dict(),
            "typed": text, "click_report": report, "checks": checks, "observations": observations, "transcript": lane.transcript}


class Driver:
    """The released cua-driver, serving this headless session."""

    def __init__(self, binary, session):
        self.binary = str(binary)
        self.session = session
        self.env = _env.child_env(
            values={
                EnvKey.WAYLAND_DISPLAY: session.wayland,
                EnvKey.HYPRLAND_INSTANCE_SIGNATURE: session.instance,
                EnvKey.CUA_DRIVER_RS_ENABLE_WAYLAND: "1",
                EnvKey.CUA_TELEMETRY: "0",
                EnvKey.DO_NOT_TRACK: "1",
            },
            remove=(EnvKey.DISPLAY,),
        )
        self.log = (session.out / "driver.log").open("a")
        self.process = None
        self.calls: list[DriverCallEntry] = []

    def start(self):
        self.process = subprocess.Popen([self.binary, "serve"], env=self.env, stdout=self.log,
                                        stderr=subprocess.STDOUT)

    def call(self, tool, args=None, *extra, timeout=60):
        command = [self.binary, "call", tool, json.dumps({"session": "cua-requalify", **(args or {})}), *extra]
        done = subprocess.run(
            command,
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        try:
            payload = json.loads(done.stdout)
        except json.JSONDecodeError:
            payload = {"raw": done.stdout[-2000:]}
        entry = DriverCallEntry(
            tool=tool,
            exit_code=done.returncode,
            stderr=done.stderr[-500:],
            reply=json.dumps(payload)[:1500],
        )
        if not self.calls or self.calls[-1] != entry:  # A polling loop logs one answer.
            self.calls.append(entry)
        return done.returncode, payload

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.log.close()


def find_window(node, pid):
    """The innermost dict anywhere in a tool reply whose pid is the window's process."""
    children = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
    for child in children:
        found = find_window(child, pid)
        if found:
            return found
    if isinstance(node, dict) and str(node.get("pid")) == str(pid):
        return node
    return None


def png_size(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 33:
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"), len(data)


def driver_smoke(session, binary):
    typed = session.out / "driver-typed.txt"
    window = session.spawn(DRIVER_CLASS, "sh", "-c", f'IFS= read -r line && printf %s "$line" > "{typed}"')
    # A newer window holds the primary seat's focus, so typing into the target is a background
    # delivery (the plugin refuses a target the primary seat is focused on); the click later
    # moves focus to the target.
    holder = session.spawn(DRIVER_HOLDER_CLASS, "sleep", "600")
    wait_for(lambda: session.json("activewindow").get("address") == holder["address"], 10,
             "the driver smoke's holder window did not take primary focus")
    time.sleep(1)  # Let the shell reach its read.
    driver = Driver(binary, session)
    checks: dict[str, bool] = {}
    evidence = DriverSmokeEvidence()
    try:
        driver.start()

        def listed():
            code, reply = driver.call("list_windows", {})
            return find_window(reply, window["pid"]) if code == 0 else None

        entry = wait_for(listed, 60, "list_windows never showed the new window")
        checks["driver_list_windows"] = True
        evidence.window = entry
        args = {key: entry[key] for key in ("pid", "window_id") if entry.get(key) is not None}

        shot = session.out / "driver-window.png"
        code, state = driver.call("get_window_state", args, "--screenshot-out-file", str(shot), timeout=120)
        size = png_size(shot) if shot.is_file() else None
        evidence.screenshot_exit = code
        evidence.screenshot_png = size
        checks["driver_screenshot"] = code == 0 and size is not None and size[0] > 0 and size[1] > 0 and size[2] > 1000

        code, _ = driver.call("type_text", {**args, "text": DRIVER_TEXT + "\n"})
        try:
            text = wait_for(lambda: typed.read_text() if typed.exists() else None, 10, "target wrote nothing")
        except TimeoutError:
            text = None
        evidence.typed = text
        checks["driver_type_text"] = code == 0 and text == DRIVER_TEXT

        x = round(window["at"][0] + window["size"][0] / 2)
        y = round(window["at"][1] + window["size"][1] / 2)
        code, clicked = driver.call("click", {"x": x, "y": y, "scope": "desktop"})
        try:
            evidence.cursor = wait_for(lambda: (lambda c: c if abs(c["x"] - x) <= 2 and abs(c["y"] - y) <= 2 else None)(
                session.json("cursorpos")), 10, "pointer did not reach the click point")
            checks["driver_click"] = code == 0 and "code" not in clicked
        except TimeoutError:
            evidence.cursor = {"wanted": [x, y], "actual": session.json("cursorpos")}
            checks["driver_click"] = False
    except Exception as error:
        # Keep every call the driver answered: they are the diagnosis.
        checks.setdefault("driver_list_windows", False)
        checks["driver_smoke"] = False
        evidence.error = f"{type(error).__name__}: {error}"
        evidence.driver_log_tail = tail(session.out / "driver.log")
    finally:
        driver.stop()
    return {"checks": checks, "evidence": evidence.to_dict(), "calls": [c.to_dict() for c in driver.calls]}


def tail(path, lines=60):
    try:
        return path.read_text(errors="replace").splitlines()[-lines:]
    except OSError:
        return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--driver", type=Path, help="a released cua-driver binary to smoke-test in the session")
    args = parser.parse_args()
    load_outcome = LoadOutcome(status="fail")
    smoke_outcome = SmokeOutcome(status="unavailable", reason="plugin did not load")
    session = Session(args.out)
    try:
        try:
            load_outcome.instance = session.start()
        except Exception as error:
            # No compositor on this runner's device is an environment limit, not a plugin failure.
            load_outcome = LoadOutcome(
                status="unavailable",
                reason=f"headless Hyprland did not start: {error}",
                compositor_log_tail=tail(args.out / "compositor.log"),
            )
            smoke_outcome.reason = "no compositor"
            return
        try:
            status, checks = load(session, args.module)
            load_outcome = LoadOutcome(
                status="pass" if all(checks.values()) else "fail",
                checks=checks,
                cua_status=status,
            )
        except Exception as error:
            load_outcome = LoadOutcome(
                status="fail",
                reason=str(error),
                compositor_log_tail=tail(args.out / "compositor.log"),
            )
            return
        if load_outcome.status != "pass":
            return
        try:
            evidence = smoke(session)
            if args.driver:
                try:
                    driven = driver_smoke(session, args.driver)
                    evidence["checks"].update(driven["checks"])
                    evidence["driver"] = {"binary": args.driver.name, **driven}
                except Exception as error:
                    evidence["checks"]["driver_smoke"] = False
                    evidence["driver"] = {"error": f"{type(error).__name__}: {error}"}
            smoke_outcome = SmokeOutcome(
                status="pass" if all(evidence["checks"].values()) else "fail",
                reason=None,
                payload=evidence,
            )
        except Exception as error:
            smoke_outcome = SmokeOutcome(
                status="fail",
                reason=f"{type(error).__name__}: {error}",
                compositor_log_tail=tail(args.out / "compositor.log"),
            )
    finally:
        session.stop()
        result = {"load": load_outcome.to_dict(), "smoke": smoke_outcome.to_dict()}
        (args.out / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
