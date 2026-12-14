"""Line-delimited Unix JSON control contract for the task process."""

import json
import socket
import threading

from gonogo_pi5.monitor import MonitorServer, TaskController


class FakeRuntime:
    def __init__(self):
        self.starts = 0
        self.stops = 0
        self.aborts = 0
        self.state = "idle"

    def start(self):
        self.starts += 1
        self.state = "running"

    def stop(self):
        self.stops += 1
        self.state = "stopped"

    def abort(self):
        self.aborts += 1
        self.state = "aborted"

    def status(self):
        return {"state": self.state}


def send_request(path, payload):
    """Send one schema-v1 JSON request and parse one JSON response."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.connect(str(path))
        client.sendall(json.dumps(payload).encode() + b"\n")
        response = b""
        while not response.endswith(b"\n"):
            response += client.recv(4096)
    return json.loads(response)


def test_monitor_echoes_request_ids_and_owns_start_stop_abort(tmp_path):
    """Return terminal states and request IDs for the monitor lifecycle API."""
    runtime = FakeRuntime()
    controller = TaskController(runtime)
    server = MonitorServer(tmp_path / "control.sock", controller)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status = send_request(server.path, {
            "schema_version": 1, "request_id": "s-1", "command": "status",
        })
        started = send_request(server.path, {
            "schema_version": 1, "request_id": "start-1", "command": "start",
        })
        stopped = send_request(server.path, {
            "schema_version": 1, "request_id": "stop-1", "command": "stop",
        })
        aborted = send_request(server.path, {
            "schema_version": 1, "request_id": "abort-1", "command": "abort",
        })

        assert status["request_id"] == "s-1"
        assert started["request_id"] == "start-1"
        assert stopped["request_id"] == "stop-1"
        assert aborted["request_id"] == "abort-1"
        assert [runtime.starts, runtime.stops, runtime.aborts] == [1, 1, 1]
        assert stopped["state"] == "stopped"
        assert aborted["state"] == "aborted"
    finally:
        server.close()
        thread.join(timeout=2)


def test_monitor_rejects_unknown_command_without_losing_request_id(tmp_path):
    """Return a structured error and echo the ID for unsupported commands."""
    runtime = FakeRuntime()
    server = MonitorServer(tmp_path / "control.sock", TaskController(runtime))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        response = send_request(server.path, {
            "schema_version": 1, "request_id": "bad-1", "command": "reconfigure",
        })
        assert response["request_id"] == "bad-1"
        assert response["ok"] is False
        assert runtime.starts == 0
    finally:
        server.close()
        thread.join(timeout=2)


def test_controller_preserves_request_id_when_runtime_status_contains_same_key():
    """Keep the protocol request ID authoritative over runtime status fields."""
    runtime = FakeRuntime()
    runtime.status = lambda: {"state": "idle", "request_id": "runtime-value"}
    response = TaskController(runtime).handle({
        "schema_version": 1, "request_id": "client-value", "command": "status",
    })

    assert response["request_id"] == "client-value"


def test_controller_rejects_malformed_request_id_and_command():
    """Reject missing IDs and unhashable commands with a structured response."""
    controller = TaskController(FakeRuntime())
    missing_id = controller.handle({"schema_version": 1, "command": "status"})
    malformed = controller.handle({
        "schema_version": 1, "request_id": "bad-command", "command": [],
    })

    assert missing_id["ok"] is False
    assert malformed["ok"] is False
    assert malformed["request_id"] == "bad-command"
