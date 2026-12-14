"""Fail-closed checks for Pi 5 reward and vacuum hardware configuration."""

import pytest

from gonogo_pi5.hardware import OutputSafetyConfig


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


@pytest.mark.parametrize("level", [None, -1, 2, "high"])
def test_invalid_active_level_never_enables_output(level):
    """Reject active-level values outside BCM logic levels 0 and 1."""
    with pytest.raises(ValueError):
        OutputSafetyConfig(19, level, 25, None, bench_approved=True)
