"""Fail-closed output configuration for reward and vacuum hardware."""

from dataclasses import dataclass


@dataclass(frozen=True)
class OutputSafetyConfig:
    """Require assigned BCM pins, logic polarity and bench approval per output."""

    reward_pin_bcm: int | None
    reward_active_level: int | None
    vacuum_pin_bcm: int | None
    vacuum_active_level: int | None
    bench_approved: bool = False

    def __post_init__(self):
        """Validate BCM numbers and active levels without inferring polarity."""
        if not isinstance(self.bench_approved, bool):
            raise ValueError("bench_approved must be a boolean")
        for name in ("reward_pin_bcm", "vacuum_pin_bcm"):
            pin = getattr(self, name)
            if pin is not None and (not isinstance(pin, int) or isinstance(pin, bool) or pin < 0):
                raise ValueError(f"{name} must be a non-negative BCM integer or None")
        for name in ("reward_active_level", "vacuum_active_level"):
            level = getattr(self, name)
            if level is not None and (not isinstance(level, int) or isinstance(level, bool) or level not in (0, 1)):
                raise ValueError(f"{name} must be logic level 0, 1, or None")
        if self.reward_pin_bcm is not None and self.reward_pin_bcm == self.vacuum_pin_bcm:
            raise ValueError("reward and vacuum outputs cannot share a BCM pin")

    @property
    def reward_enabled(self):
        """Return true only for an explicit reward pin, polarity and approval."""
        return bool(
            self.bench_approved
            and self.reward_pin_bcm is not None
            and self.reward_active_level in (0, 1)
        )

    @property
    def vacuum_enabled(self):
        """Return true only for an explicit vacuum pin, polarity and approval."""
        return bool(
            self.bench_approved
            and self.vacuum_pin_bcm is not None
            and self.vacuum_active_level in (0, 1)
        )

    def require_reward(self):
        """Raise unless reward hardware has complete approved configuration."""
        if not self.reward_enabled:
            raise RuntimeError("reward output is disabled pending approved wiring and polarity")

    def require_vacuum(self):
        """Raise unless vacuum hardware has complete approved configuration."""
        if not self.vacuum_enabled:
            raise RuntimeError("vacuum output is disabled pending approved wiring and polarity")


class SafetyGatedPump:
    """Gate legacy reward()/vacuum calls before delegating to the pump driver."""

    def __init__(self, pump, safety_config):
        """Wrap a pump with reward(*args) and an OutputSafetyConfig instance."""
        if not callable(getattr(pump, "reward", None)):
            raise TypeError("pump must implement reward(port, duration, interval, count)")
        if not isinstance(safety_config, OutputSafetyConfig):
            raise TypeError("safety_config must be an OutputSafetyConfig")
        self._pump = pump
        self._safety_config = safety_config

    def reward(self, port, duration, interval, count):
        """Forward one legacy output request after approval.

        ``port`` is ``"1"`` (reward) or ``"vacuum"``; duration and interval
        are seconds and count is an integer pulse count. Return the wrapped
        pump's result without changing these values.
        """
        if port == "vacuum":
            self._safety_config.require_vacuum()
        elif port == "1":
            self._safety_config.require_reward()
        else:
            raise ValueError(f"unsupported legacy output role: {port!r}")
        return self._pump.reward(port, duration, interval, count)
