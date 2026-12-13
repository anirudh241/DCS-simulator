"""Coordinates the entire simulation."""

from dataclasses import dataclass

from controllers.level_controller import LevelController, LevelControlSnapshot
from models.drum import Drum, INITIAL_LEVEL
from models.sensor import BoilerSensorSuite, ProcessSensorSnapshot
from models.valve import ControlValve


@dataclass(frozen=True)
class ControlSample:
    """Controller inputs and resulting valve/process values from a single step."""

    step_number: int
    control: LevelControlSnapshot
    valve_position_pct: float
    feedwater_flow: float
    resulting_level_mm: float
    true_level_mm: float = INITIAL_LEVEL
    sensors: ProcessSensorSnapshot | None = None


class SimulationEngine:

    def __init__(self, sensor_seed: int | None = None):
        self._sensor_seed = sensor_seed
        self.dt = 0.1
        self.step_number = 0
        self.blowdown_pct: float = 0.0
        self.last_control_sample: ControlSample | None = None
        self._last_valid_level_mm: float = INITIAL_LEVEL

        self.drum = Drum()
        self.valve = ControlValve()
        self.sensors = BoilerSensorSuite(seed=sensor_seed)

        self.valve.set_position(
            self.drum.feedwater_flow
            / self.valve.max_flow
            * 100.0
        )

        self.controller = LevelController(
            max_feedwater_flow=self.valve.max_flow
        )
        self._base_kp = self.controller.pid.kp

    def read_sensors(self, snapshot=None, feedwater_flow: float | None = None) -> ProcessSensorSnapshot:
        snap = snapshot or self.drum.snapshot()
        fw = self.valve.flow if feedwater_flow is None else feedwater_flow
        return self.sensors.sample(snap, fw, self.dt)

    def set_blowdown(self, blowdown_pct: float):
        self.blowdown_pct = max(0.0, float(blowdown_pct))

    def set_kp_multiplier(self, multiplier: float):
        self.controller.pid.kp = self._base_kp * max(0.1, float(multiplier))

    def step(self):
        snapshot = self.drum.snapshot()
        sensor_snap = self.sensors.sample(snapshot, self.valve.flow, self.dt)

        if sensor_snap.level.is_valid:
            controller_level_mm = sensor_snap.level.measured_value
            self._last_valid_level_mm = controller_level_mm
        else:
            controller_level_mm = self._last_valid_level_mm

        valve_position = self.controller.compute_valve_position(
            level_mm=controller_level_mm,
            steam_demand_pct=snapshot.steam_demand_pct,
            dt=self.dt,
        )

        self.valve.set_position(valve_position)

        net_feedwater = max(0.0, self.valve.flow - self.blowdown_pct)
        self.drum.update(
            feedwater_flow=net_feedwater,
            dt=self.dt,
        )

        self.step_number += 1
        self.last_control_sample = ControlSample(
            step_number=self.step_number,
            control=self.controller.last_snapshot,
            valve_position_pct=self.valve.position_pct,
            feedwater_flow=self.valve.flow,
            resulting_level_mm=self.drum.level_mm,
            true_level_mm=snapshot.level_mm,
            sensors=sensor_snap,
        )

        return self.drum.snapshot()

    def set_steam_demand(self, demand):
        self.drum.set_steam_demand(demand)

    def set_level_setpoint(self, setpoint_mm):
        self.controller.pid.setpoint = float(setpoint_mm)

    def reset(self):
        self.__init__(sensor_seed=self._sensor_seed)