"""Unix JSON v1 control endpoint for an independently running task process."""

import json
import errno
import os
import stat
import socketserver
import socket
import threading


class TaskController:
    """Serialize status, start, stop and abort calls to an injected runtime."""

    def __init__(self, runtime):
        """Accept a runtime implementing start(), stop(), abort(), and status()."""
        for method in ("start", "stop", "abort", "status"):
            if not callable(getattr(runtime, method, None)):
                raise TypeError(f"runtime must implement {method}()")
        self.runtime = runtime
        self._lock = threading.RLock()

    def handle(self, request):
        """Handle a schema-v1 mapping and return a response mapping.

        A valid request includes a non-empty string request_id and one of the
        string commands status/start/stop/abort. The response always echoes
        the input request_id; runtime status must be a JSON-compatible dict.
        """
        request_id = request.get("request_id") if isinstance(request, dict) else None
        response = {"schema_version": 1, "request_id": request_id, "ok": False}
        if (
            not isinstance(request, dict)
            or type(request.get("schema_version")) is not int
            or request["schema_version"] != 1
        ):
            response["error"] = "schema_version must be 1"
            return response
        if not isinstance(request_id, str) or not request_id:
            response["error"] = "request_id must be a non-empty string"
            return response
        command = request.get("command")
        if not isinstance(command, str) or command not in {"status", "start", "stop", "abort"}:
            response["error"] = "unsupported command"
            return response
        with self._lock:
            try:
                if command != "status":
                    getattr(self.runtime, command)()
                status = self.runtime.status()
                if not isinstance(status, dict):
                    raise TypeError("runtime.status() must return a dictionary")
                response.update(status)
                response["schema_version"] = 1
                response["request_id"] = request_id
                response["ok"] = True
            except Exception as error:  # Surface failures without killing the socket loop.
                response["error"] = f"{type(error).__name__}: {error}"
        return response


class _ControlServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, path, controller, max_request_bytes):
        self.controller = controller
        self.max_request_bytes = max_request_bytes
        super().__init__(str(path), _RequestHandler)


class _RequestHandler(socketserver.StreamRequestHandler):
    """Read one UTF-8 JSON line and write one response line per connection."""

    def handle(self):
        raw = self.rfile.readline(self.server.max_request_bytes + 1)
        if len(raw) > self.server.max_request_bytes:
            response = {"schema_version": 1, "request_id": None, "ok": False, "error": "request too large"}
        else:
            try:
                request = json.loads(raw.decode("utf-8"))
                response = self.server.controller.handle(request)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                response = {"schema_version": 1, "request_id": None, "ok": False, "error": str(error)}
        self.wfile.write(json.dumps(response, separators=(",", ":")).encode("utf-8") + b"\n")


class MonitorServer:
    """Own a Unix socket and expose the monitor's line-delimited JSON API."""

    def __init__(self, path, controller, max_request_bytes=65536):
        """Bind the socket at path; request cap is a positive number of bytes."""
        if max_request_bytes <= 0:
            raise ValueError("max_request_bytes must be positive")
        self.path = os.fspath(path)
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if os.path.lexists(self.path):
            if not stat.S_ISSOCK(os.stat(self.path).st_mode):
                raise RuntimeError(f"refusing to replace non-socket control path: {self.path}")
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(self.path)
            except OSError as error:
                if error.errno not in (errno.ECONNREFUSED, errno.ENOENT):
                    raise
                os.unlink(self.path)
            else:
                raise RuntimeError(f"control socket is already active: {self.path}")
            finally:
                probe.close()
        self._server = _ControlServer(self.path, controller, max_request_bytes)

    def serve_forever(self):
        """Serve requests until close() is called from another thread."""
        self._server.serve_forever(poll_interval=0.1)

    def close(self):
        """Stop the socket loop and unlink its filesystem socket path."""
        self._server.shutdown()
        self._server.server_close()
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
