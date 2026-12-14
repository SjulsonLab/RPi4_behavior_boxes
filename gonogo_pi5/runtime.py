"""Process lifecycle adapter used by the rig monitor control socket."""

from datetime import datetime, timezone
import json
import os
import threading


class ProcessTaskRuntime:
    """Wrap non-blocking task lifecycle callbacks and persist each state change.

    The start callback should launch or signal the task loop without blocking
    for the full session. Stop and abort callbacks must return only after their
    respective cleanup has completed.
    """

    def __init__(self, start_callback, stop_callback, abort_callback, state_path, session_id):
        """Store callbacks, a JSON state path, and a non-empty session identifier."""
        for name, callback in (
            ("start_callback", start_callback),
            ("stop_callback", stop_callback),
            ("abort_callback", abort_callback),
        ):
            if not callable(callback):
                raise TypeError(f"{name} must be callable")
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("session_id must be a non-empty string")
        self._start_callback = start_callback
        self._stop_callback = stop_callback
        self._abort_callback = abort_callback
        self.state_path = os.fspath(state_path)
        self.session_id = session_id
        self._state = "idle"
        self._lock = threading.RLock()
        self._started_at = None
        self._updated_at = None
        self._error = None
        self._persist()

    def start(self):
        """Launch the task once from idle; persist running or failed status."""
        with self._lock:
            if self._state != "idle":
                raise RuntimeError(f"cannot start task from state {self._state}")
            try:
                self._start_callback()
            except Exception as error:
                self._state = "failed"
                self._error = f"{type(error).__name__}: {error}"
                self._persist()
                raise
            self._state = "running"
            self._started_at = self._now()
            self._persist()

    def stop(self):
        """Run graceful task cleanup and persist a stopped terminal state."""
        with self._lock:
            self._require_running()
            self._finish(self._stop_callback, "stopped")

    def abort(self):
        """Run emergency cleanup and persist an aborted terminal state."""
        with self._lock:
            if self._state not in {"running", "failed"}:
                raise RuntimeError(f"cannot abort task from state {self._state}")
            self._finish(self._abort_callback, "aborted")

    def status(self):
        """Return JSON-compatible state, session ID and UTC timestamps."""
        with self._lock:
            return {
                "state": self._state,
                "session_id": self.session_id,
                "started_at": self._started_at,
                "updated_at": self._updated_at,
                "error": self._error,
            }

    def _require_running(self):
        """Enforce that normal stop applies to an active task only."""
        if self._state != "running":
            raise RuntimeError(f"cannot stop task from state {self._state}")

    def _finish(self, callback, terminal_state):
        """Run cleanup and persist its terminal result or failure."""
        try:
            callback()
        except Exception as error:
            self._state = "failed"
            self._error = f"{type(error).__name__}: {error}"
            self._persist()
            raise
        self._state = terminal_state
        self._persist()

    def _persist(self):
        """Atomically replace the small JSON lifecycle artifact on disk."""
        self._updated_at = self._now()
        payload = json.dumps(self.status(), indent=2, sort_keys=True) + "\n"
        parent = os.path.dirname(self.state_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        temporary_path = f"{self.state_path}.tmp"
        with open(temporary_path, "w", encoding="utf-8") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, self.state_path)

    @staticmethod
    def _now():
        """Return an ISO-8601 UTC timestamp with millisecond precision."""
        return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
