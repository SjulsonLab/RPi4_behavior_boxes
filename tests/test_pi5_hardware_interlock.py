"""Fail-closed checks for Pi 5 reward and vacuum hardware configuration."""

import pytest

from gonogo_pi5.hardware import OutputSafetyConfig, SafetyGatedPump


def test_reward_and_vacuum_outputs_are_disabled_without_approved_polarity():
    """Require explicit pin, active level, and bench approval for outputs."""
    config = OutputSafetyConfig(
        reward_pin_bcm=19,
        reward_active_level=None,
        vacuum_pin_bcm=25,
        vacuum_active_level=None,
        bench_approved=False,
    )

    assert config.reward_enabled is False
    assert config.vacuum_enabled is False


def test_output_enable_requires_validated_polarity_and_approval():
    """Permit each output only when its complete configuration is explicit."""
    config = OutputSafetyConfig(
        reward_pin_bcm=19,
        reward_active_level=1,
        vacuum_pin_bcm=25,
        vacuum_active_level=0,
        bench_approved=True,
    )

    assert config.reward_enabled is True
    assert config.vacuum_enabled is True


def test_unconfigured_active_level_stays_disabled_even_when_bench_approved():
    """Treat None as an unconfigured level that can never enable an output."""
    config = OutputSafetyConfig(19, None, 25, None, bench_approved=True)

    assert config.reward_enabled is False
    assert config.vacuum_enabled is False


@pytest.mark.parametrize("level", [-1, 2, "high"])
def test_invalid_active_level_never_enables_output(level):
    """Reject configured active levels outside BCM logic levels 0 and 1."""
    with pytest.raises(ValueError):
        OutputSafetyConfig(19, level, 25, None, bench_approved=True)


def test_safety_gated_pump_blocks_reward_and_vacuum_until_approved():
    """Do not call the injected physical pump for disabled output roles."""
    class FakePump:
        def __init__(self):
            self.calls = []

        def reward(self, *args):
            self.calls.append(args)

    pump = FakePump()
    gated = SafetyGatedPump(pump, OutputSafetyConfig(19, None, 25, None))

    with pytest.raises(RuntimeError):
        gated.reward("1", 0.03, 0.01, 6)
    with pytest.raises(RuntimeError):
        gated.reward("vacuum", 0.1, 0.1, 1)
    assert pump.calls == []


def test_safety_gated_pump_preserves_approved_legacy_pulse_arguments():
    """Forward the six-pulse task request unchanged after reward approval."""
    class FakePump:
        def __init__(self):
            self.calls = []

        def reward(self, *args):
            self.calls.append(args)

    pump = FakePump()
    config = OutputSafetyConfig(19, 1, 25, 0, bench_approved=True)
    gated = SafetyGatedPump(pump, config)

    gated.reward("1", 0.03, 0.01, 6)

    assert pump.calls == [("1", 0.03, 0.01, 6)]
