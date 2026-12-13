"""Transmitter / sensor model for process measurements and fault injection."""

from dataclasses import dataclass
from enum import Enum
import math
import random


class SensorFault(str, Enum):
    NORMAL = "NORMAL"
    NOISY = "NOISY"
    BIAS = "BIAS"
    DRIFT = "DRIFT"
    STUCK = "STUCK"
    SPIKE = "SPIKE"
    BAD_SIGNAL = "BAD_SIGNAL"


@dataclass(frozen=True)
class SensorReading:
    tag: str
    unit: str
    true_value: float
    raw_value: float
    measured_value: float
    fault: SensorFault

    @property
    def is_valid(self) -> bool:
        return self.fault is not SensorFault.BAD_SIGNAL and math.isfinite(self.measured_value)

    @property
    def error_from_true(self) -> float:
        if not self.is_valid:
            return float("nan")
        return self.measured_value - self.true_value


@dataclass
class TransmitterConfig:
    tag: str
    unit: str
    min_value: float
    max_value: float
    noise_std: float = 0.0
    bias: float = 0.0
    drift_per_sec: float = 0.0
    lag_tau_s: float = 0.0
    spike_prob_per_sec: float = 0.0
    spike_magnitude: float = 0.0
    seed: int | None = None


class Transmitter:
    """Models a field transmitter converting true process state into a PV."""

    def __init__(self, config: TransmitterConfig):
        self.config = config
        self._rng = random.Random(config.seed)
        self.fault: SensorFault = SensorFault.NORMAL
        self.fault_bias: float = 0.0
        self.fault_drift_rate: float = 0.0
        self.fault_noise_std: float | None = None
        self.fault_spike_magnitude: float | None = None
        self._accumulated_drift: float = 0.0
        self._filtered_value: float | None = None
        self._stuck_value: float | None = None
        self.last_reading: SensorReading | None = None

    def set_fault(
        self,
        fault: SensorFault,
        *,
        bias: float = 0.0,
        drift_per_sec: float = 0.0,
        noise_std: float | None = None,
        spike_magnitude: float | None = None,
    ):
        self.fault = SensorFault(fault)
        self.fault_bias = float(bias)
        self.fault_drift_rate = float(drift_per_sec)
        self.fault_noise_std = noise_std
        self.fault_spike_magnitude = spike_magnitude
        if self.fault is SensorFault.STUCK and self.last_reading is not None:
            fallback = (
                self.last_reading.measured_value
                if self.last_reading.is_valid
                else self.last_reading.true_value
            )
            self._stuck_value = fallback

    def clear_fault(self):
        self.set_fault(SensorFault.NORMAL)

    def reset(self):
        self._accumulated_drift = 0.0
        self._filtered_value = None
        self._stuck_value = None
        self.last_reading = None
        self.clear_fault()

    def sample(self, true_value: float, dt: float) -> SensorReading:
        if dt <= 0:
            raise ValueError("dt must be > 0")

        true_val = float(true_value)
        cfg = self.config

        if self.fault is SensorFault.BAD_SIGNAL:
            reading = SensorReading(
                tag=cfg.tag,
                unit=cfg.unit,
                true_value=true_val,
                raw_value=float("nan"),
                measured_value=float("nan"),
                fault=self.fault,
            )
            self.last_reading = reading
            return reading

        if self.fault is SensorFault.STUCK:
            if self._stuck_value is None:
                self._stuck_value = true_val
            stuck_val = self._stuck_value
            reading = SensorReading(
                tag=cfg.tag,
                unit=cfg.unit,
                true_value=true_val,
                raw_value=stuck_val,
                measured_value=stuck_val,
                fault=self.fault,
            )
            self.last_reading = reading
            return reading

        drift_rate = cfg.drift_per_sec + (
            self.fault_drift_rate if self.fault is SensorFault.DRIFT else 0.0
        )
        self._accumulated_drift += drift_rate * dt

        total_bias = cfg.bias + (
            self.fault_bias if self.fault is SensorFault.BIAS else 0.0
        )

        noise_sigma = cfg.noise_std
        if self.fault is SensorFault.NOISY:
            noise_sigma = (
                self.fault_noise_std
                if self.fault_noise_std is not None
                else max(cfg.noise_std * 3.0, 2.0)
            )

        noise = self._rng.gauss(0.0, noise_sigma) if noise_sigma > 0 else 0.0

        spike = 0.0
        spike_prob = cfg.spike_prob_per_sec + (
            0.05 if self.fault is SensorFault.SPIKE else 0.0
        )
        if spike_prob > 0 and self._rng.random() < min(1.0, spike_prob * dt):
            mag = (
                self.fault_spike_magnitude
                if self.fault_spike_magnitude is not None
                else (cfg.spike_magnitude or 35.0)
            )
            spike = self._rng.choice((-1.0, 1.0)) * mag

        raw_val = max(
            cfg.min_value,
            min(cfg.max_value, true_val + total_bias + self._accumulated_drift + noise + spike),
        )

        if self._filtered_value is None or cfg.lag_tau_s <= 0:
            measured_val = raw_val
        else:
            alpha = 1.0 - math.exp(-dt / cfg.lag_tau_s)
            measured_val = self._filtered_value + alpha * (raw_val - self._filtered_value)

        self._filtered_value = measured_val
        reading = SensorReading(
            tag=cfg.tag,
            unit=cfg.unit,
            true_value=true_val,
            raw_value=raw_val,
            measured_value=measured_val,
            fault=self.fault,
        )
        self.last_reading = reading
        return reading


@dataclass(frozen=True)
class ProcessSensorSnapshot:
    level: SensorReading          # LT-001 (mm)
    pressure: SensorReading       # PT-001 (bar)
    temperature: SensorReading    # TT-001 (°C)
    steam_flow: SensorReading     # FT-002 (%)
    feedwater_flow: SensorReading # FT-001 (%)


class BoilerSensorSuite:
    """Bundle of transmitters for the boiler drum loop."""

    def __init__(self, seed: int | None = None):
        self.level = Transmitter(
            TransmitterConfig("LT-001", "mm", 0.0, 1000.0, spike_magnitude=40.0, seed=seed)
        )
        self.pressure = Transmitter(
            TransmitterConfig(
                "PT-001", "bar", 0.0, 250.0, spike_magnitude=5.0,
                seed=None if seed is None else seed + 1,
            )
        )
        self.temperature = Transmitter(
            TransmitterConfig(
                "TT-001", "°C", 0.0, 800.0, spike_magnitude=15.0,
                seed=None if seed is None else seed + 2,
            )
        )
        self.steam_flow = Transmitter(
            TransmitterConfig(
                "FT-002", "%", 0.0, 150.0, spike_magnitude=10.0,
                seed=None if seed is None else seed + 3,
            )
        )
        self.feedwater_flow = Transmitter(
            TransmitterConfig(
                "FT-001", "%", 0.0, 150.0, spike_magnitude=10.0,
                seed=None if seed is None else seed + 4,
            )
        )
        self.last_snapshot: ProcessSensorSnapshot | None = None

    def by_tag(self) -> dict[str, Transmitter]:
        return {
            "LT-001": self.level,
            "PT-001": self.pressure,
            "TT-001": self.temperature,
            "FT-002": self.steam_flow,
            "FT-001": self.feedwater_flow,
        }

    def sample(self, drum_snapshot, feedwater_flow: float, dt: float) -> ProcessSensorSnapshot:
        snap = ProcessSensorSnapshot(
            level=self.level.sample(drum_snapshot.level_mm, dt),
            pressure=self.pressure.sample(drum_snapshot.pressure_bar, dt),
            temperature=self.temperature.sample(drum_snapshot.temperature_c, dt),
            steam_flow=self.steam_flow.sample(drum_snapshot.steam_flow, dt),
            feedwater_flow=self.feedwater_flow.sample(feedwater_flow, dt),
        )
        self.last_snapshot = snap
        return snap

    def reset(self):
        for tx in self.by_tag().values():
            tx.reset()
        self.last_snapshot = None