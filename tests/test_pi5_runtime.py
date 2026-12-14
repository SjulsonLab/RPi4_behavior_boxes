"""Process lifecycle and terminal artifact contract for monitor integration."""

import json

import pytest

from gonogo_pi5.runtime import ProcessTaskRuntime


def test_process_runtime_persists_terminal_status_and_cleans_up(tmp_path):
    """Write lifecycle state as JSON and run cleanup exactly once on stop."""
    calls = []
    state_path = tmp_path / "session-state.json"
    runtime = ProcessTaskRuntime(
        start_callback=lambda: calls.append("start"),
        stop_callback=lambda: calls.append("stop"),
        abort_callback=lambda: calls.append("abort"),
        state_path=state_path,
        session_id="pi5-test-session",
    )

    runtime.start()
    runtime.stop()

    state = runtime.status()
    artifact = json.loads(state_path.read_text())
    assert calls == ["start", "stop"]
    assert state["state"] == "stopped"
    assert state["session_id"] == "pi5-test-session"
    assert artifact["state"] == "stopped"


def test_process_runtime_abort_invokes_emergency_cleanup(tmp_path):
    """Use the abort callback and persist aborted as a terminal state."""
    calls = []
    runtime = ProcessTaskRuntime(
        start_callback=lambda: calls.append("start"),
        stop_callback=lambda: calls.append("stop"),
        abort_callback=lambda: calls.append("abort"),
        state_path=tmp_path / "session-state.json",
        session_id="abort-test",
    )

    runtime.start()
    runtime.abort()

    assert calls == ["start", "abort"]
    assert runtime.status()["state"] == "aborted"


def test_process_runtime_rejects_duplicate_start(tmp_path):
    """Prevent a second session start while the current task is running."""
    runtime = ProcessTaskRuntime(
        start_callback=lambda: None,
        stop_callback=lambda: None,
        abort_callback=lambda: None,
        state_path=tmp_path / "session-state.json",
        session_id="duplicate-test",
    )
    runtime.start()
    with pytest.raises(RuntimeError):
        runtime.start()
