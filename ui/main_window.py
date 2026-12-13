"""High-performance operator display for the boiler drum simulator."""

import math
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFrame, QGraphicsScene, QGraphicsView,
    QGridLayout, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from controllers.simulation_engine import SimulationEngine
from models.alarm import AlarmManager, AlarmPriority
from models.sensor import SensorFault
from models.trend_history import TrendHistory
from ui.alarm_widget import ALARM_STYLESHEET, AlarmDashboard
from ui.alarm_sound import AlarmSound
from ui.analysis_widget import AnalysisDashboard
from ui.control_widget import CONTROL_STYLESHEET, ControlDashboard
from ui.sensor_widget import SENSOR_STYLESHEET, SensorDashboard
from ui.zoom_view import ZoomGraphicsView
from ui.mimic_scene import build_layout
from ui.trend_widget import TREND_STYLESHEET, TrendDashboard


SCENE_WIDTH = 1460
SCENE_HEIGHT = 760
COLOR_BACKGROUND = QColor(30, 34, 39)


def _fmt_num(val: float, decimals: int = 1, bad_label: str = "BAD") -> str:
    return f"{val:.{decimals}f}" if math.isfinite(val) else bad_label


class MetricTile(QFrame):
    """Compact process value used in the overview strip."""

    def __init__(self, caption, value, parent=None):
        super().__init__(parent)
        self.setObjectName("metricTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(1)
        caption_label = QLabel(caption.upper())
        caption_label.setObjectName("metricCaption")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("metricValue")
        layout.addWidget(caption_label)
        layout.addWidget(self.value_label)

    def set_value(self, value):
        self.value_label.setText(value)


class ControllerFaceplate(QFrame):
    """Operator faceplate for LIC-001 and the load disturbance."""

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.setObjectName("faceplate")
        self.setMinimumWidth(280)
        self.setMaximumWidth(320)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        eyebrow = QLabel("DRUM LEVEL CONTROL")
        eyebrow.setObjectName("eyebrow")
        title_row = QHBoxLayout()
        title = QLabel("LIC-001")
        title.setObjectName("faceplateTitle")
        mode = QLabel("AUTO")
        mode.setObjectName("autoBadge")
        mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(title)
        title_row.addStretch()
        title_row.addWidget(mode)
        subtitle = QLabel("Boiler drum level controller")
        subtitle.setObjectName("mutedLabel")
        root.addWidget(eyebrow)
        root.addLayout(title_row)
        root.addWidget(subtitle)
        root.addWidget(self._separator())

        values = QGridLayout()
        values.setHorizontalSpacing(8)
        values.setVerticalSpacing(10)
        self.pv_value = self._large_value("500.0", "mm")
        self.pv_value.setObjectName("faceplatePVNormal")
        self.sp_value = self._large_value("500.0", "mm")
        self.out_value = self._large_value("60.0", "%")
        for column, names in enumerate((
            ("PV", "LT-001"), ("SP", "SETPOINT"), ("OUT", "VALVE CMD")
        )):
            values.addWidget(self._value_caption(*names), 0, column)
        values.addWidget(self.pv_value, 1, 0)
        values.addWidget(self.sp_value, 1, 1)
        values.addWidget(self.out_value, 1, 2)
        root.addLayout(values)

        self.deviation = QLabel("ERROR (SP − PV)   +0.0 mm")
        self.deviation.setToolTip("Positive error: level is below the requested setpoint. Negative error: level is above it.")
        self.deviation.setObjectName("deviationNormal")
        root.addWidget(self.deviation)
        root.addWidget(self._separator())

        root.addWidget(self._field_caption("LEVEL SETPOINT"))
        self.level_setpoint = QDoubleSpinBox()
        self.level_setpoint.setObjectName("operatorInput")
        self.level_setpoint.setRange(300.0, 700.0)
        self.level_setpoint.setDecimals(1)
        self.level_setpoint.setSingleStep(5.0)
        self.level_setpoint.setValue(engine.controller.setpoint_mm)
        self.level_setpoint.setSuffix(" mm")
        root.addWidget(self.level_setpoint)

        root.addWidget(self._field_caption("STEAM LOAD DEMAND"))
        self.steam_demand = QDoubleSpinBox()
        self.steam_demand.setObjectName("operatorInput")
        self.steam_demand.setRange(0.0, 100.0)
        self.steam_demand.setDecimals(1)
        self.steam_demand.setSingleStep(5.0)
        self.steam_demand.setValue(engine.drum.steam_demand_pct)
        self.steam_demand.setSuffix(" %")
        root.addWidget(self.steam_demand)

        note = QLabel(
            "Feedforward follows steam demand. PID trim corrects the "
            "remaining drum-level error."
        )
        note.setWordWrap(True)
        note.setObjectName("faceplateNote")
        root.addWidget(note)
        root.addStretch()
        self.output_status = QLabel("CONTROL OUTPUT TRACKING")
        self.output_status.setWordWrap(True)
        self.output_status.setObjectName("trackingLabel")
        root.addWidget(self.output_status)

    @staticmethod
    def _separator():
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("separator")
        return line

    @staticmethod
    def _field_caption(text):
        label = QLabel(text)
        label.setObjectName("fieldCaption")
        return label

    @staticmethod
    def _value_caption(short_name, long_name):
        label = QLabel(f"{short_name}\n{long_name}")
        label.setObjectName("valueCaption")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return label

    @staticmethod
    def _large_value(value, unit):
        label = QLabel(f"{value}\n{unit}")
        label.setObjectName("faceplateValue")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return label

    def update_values(self, level, setpoint, output, alarm_priority=None):
        pv_str = _fmt_num(level, 1)
        self.pv_value.setText(f"{pv_str}\nmm")
        self.sp_value.setText(f"{setpoint:.1f}\nmm")
        self.out_value.setText(f"{output:.1f}\n%")
        if math.isfinite(level):
            error = setpoint - level
            self.deviation.setText(f"ERROR (SP − PV)   {error:+.1f} mm")
            large_err = abs(error) >= 25.0
            saturated = (output >= 99.9 and error > 1.0) or (output <= 0.1 and error < -1.0)
        else:
            self.deviation.setText("ERROR (SP − PV)   BAD PV")
            large_err = False
            saturated = False

        name = "deviationWarning" if large_err else "deviationNormal"
        if self.deviation.objectName() != name:
            self.deviation.setObjectName(name)
            self.deviation.style().unpolish(self.deviation)
            self.deviation.style().polish(self.deviation)

        status_name = "saturationLabel" if saturated else "trackingLabel"
        status_text = (
            "OUTPUT SATURATED — MAXIMUM CONTROL EFFORT"
            if saturated
            else "CONTROL OUTPUT TRACKING"
        )
        self.output_status.setText(status_text)
        if self.output_status.objectName() != status_name:
            self.output_status.setObjectName(status_name)
            self.output_status.style().unpolish(self.output_status)
            self.output_status.style().polish(self.output_status)

        pv_name = {
            AlarmPriority.CRITICAL: "faceplatePVCritical",
            AlarmPriority.WARNING: "faceplatePVWarning",
        }.get(alarm_priority, "faceplatePVNormal")
        if self.pv_value.objectName() != pv_name:
            self.pv_value.setObjectName(pv_name)
            self.pv_value.style().unpolish(self.pv_value)
            self.pv_value.style().polish(self.pv_value)


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("DCS Simulator | Boiler Unit 01")
        self.resize(1500, 900)
        self.setMinimumSize(1120, 700)
        self.engine = SimulationEngine()
        self.elapsed_seconds = 0.0
        self.trend_history = TrendHistory(max_samples=7200)
        self.alarm_manager = AlarmManager()
        self.alarm_sound = AlarmSound(self)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._simulation_tick)
        self._build_ui()
        self._connect_commands()
        self._apply_theme()
        initial_snapshot = self.engine.drum.snapshot()
        initial_sensors = self.engine.read_sensors(initial_snapshot, self.engine.valve.flow)
        self._evaluate_alarms(initial_sensors)
        self._update_display(initial_snapshot, initial_sensors)
        self._record_trend_sample(initial_snapshot, initial_sensors)

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("appRoot")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_simulation_bar())
        workspace = QWidget()
        workspace_layout = QHBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)
        workspace_layout.addWidget(self._build_navigation())

        self.display_stack = QStackedWidget()
        self.overview_page = self._build_process_area()
        self.sensor_dashboard = SensorDashboard()
        self.control_dashboard = ControlDashboard()
        self.trend_dashboard = TrendDashboard()
        self.analysis_dashboard = AnalysisDashboard()
        self.trend_dashboard.clear_requested.connect(self._clear_trend_history)
        self.alarm_dashboard = AlarmDashboard()
        self.alarm_dashboard.acknowledge_requested.connect(self._acknowledge_alarm)
        self.alarm_dashboard.acknowledge_all_requested.connect(self._acknowledge_all_alarms)
        self.display_stack.addWidget(self.overview_page)
        self.display_stack.addWidget(self.sensor_dashboard)
        self.display_stack.addWidget(self.control_dashboard)
        self.display_stack.addWidget(self.trend_dashboard)
        self.display_stack.addWidget(self.analysis_dashboard)
        self.display_stack.addWidget(self.alarm_dashboard)
        workspace_layout.addWidget(self.display_stack, 1)

        self.faceplate = ControllerFaceplate(self.engine)
        workspace_layout.addWidget(self.faceplate)
        root.addWidget(workspace, 1)
        root.addWidget(self._build_alarm_banner())
        self.setCentralWidget(central)

    def _build_header(self):
        header = QFrame()
        header.setObjectName("topHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(18, 9, 18, 9)
        layout.setSpacing(14)
        brand = QLabel("DCS")
        brand.setObjectName("brandMark")
        title = QLabel("BOILER UNIT 01")
        title.setObjectName("unitTitle")
        self.page_title = QLabel("DRUM LEVEL OVERVIEW")
        self.page_title.setObjectName("pageTitle")
        self.run_badge = QLabel("●  READY")
        self.run_badge.setObjectName("stoppedBadge")
        self.sim_time = QLabel("SIM  00:00:00")
        self.sim_time.setObjectName("headerMeta")
        self.alarm_count = QLabel("ALARMS  0")
        self.alarm_count.setObjectName("headerMeta")
        layout.addWidget(brand)
        layout.addWidget(title)
        layout.addWidget(self._vertical_line())
        layout.addWidget(self.page_title)
        layout.addStretch()
        layout.addWidget(self.alarm_count)
        return header

    def _build_simulation_bar(self):
        bar = QFrame()
        bar.setObjectName("simulationBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 6, 18, 6)
        layout.setSpacing(10)
        layout.addWidget(self.run_badge)
        layout.addWidget(self.sim_time)
        self.simulation_hint = QLabel("Ready · press Start to advance the process")
        self.simulation_hint.setObjectName("mutedLabel")
        layout.addWidget(self.simulation_hint)
        layout.addStretch()

        fault_tag_label = QLabel("SENSOR")
        fault_tag_label.setObjectName("mutedLabel")
        self.fault_tag_combo = QComboBox()
        self.fault_tag_combo.setObjectName("trendWindow")
        for tag in ("LT-001", "PT-001", "TT-001", "FT-001", "FT-002"):
            self.fault_tag_combo.addItem(tag, tag)

        self.fault_mode_combo = QComboBox()
        self.fault_mode_combo.setObjectName("trendWindow")
        for fault in SensorFault:
            self.fault_mode_combo.addItem(fault.value, fault)

        layout.addWidget(fault_tag_label)
        layout.addWidget(self.fault_tag_combo)
        layout.addWidget(self.fault_mode_combo)

        sound_label = QLabel("BUZZER")
        sound_label.setObjectName("mutedLabel")
        self.buzzer_volume = QSlider(Qt.Orientation.Horizontal)
        self.buzzer_volume.setRange(0, 100)
        self.buzzer_volume.setValue(70)
        self.buzzer_volume.setFixedWidth(75)
        self.buzzer_volume.setAccessibleName("Alarm buzzer volume")
        self.buzzer_volume.setToolTip("Alarm buzzer volume · 0 mutes audio")
        self.buzzer_volume.valueChanged.connect(self.alarm_sound.set_volume)
        self.alarm_sound.set_volume(self.buzzer_volume.value())
        layout.addWidget(sound_label)
        layout.addWidget(self.buzzer_volume)

        self.start_button = QPushButton("▶  START")
        self.start_button.setObjectName("startButton")
        self.stop_button = QPushButton("PAUSE")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setToolTip("Freeze simulation time and values; Resume continues the same run.")
        self.stop_button.setEnabled(False)
        layout.addWidget(self.start_button)
        layout.addWidget(self.stop_button)
        return bar

    def _build_navigation(self):
        nav = QFrame()
        nav.setObjectName("navigation")
        nav.setFixedWidth(116)
        layout = QVBoxLayout(nav)
        layout.setContentsMargins(9, 14, 9, 14)
        layout.setSpacing(7)
        self.overview_button = QPushButton("▦\nOVERVIEW")
        self.overview_button.setObjectName("navActive")
        self.overview_button.setCheckable(True)
        self.overview_button.setChecked(True)
        self.overview_button.clicked.connect(self.show_overview)

        self.sensors_button = QPushButton("◈\nSENSORS")
        self.sensors_button.setObjectName("navButton")
        self.sensors_button.setCheckable(True)
        self.sensors_button.setToolTip("Inspect true vs. measured transmitters and live tweaks")
        self.sensors_button.clicked.connect(self.show_sensors)

        self.trends_button = QPushButton("⌁\nTRENDS")
        self.trends_button.setObjectName("navButton")
        self.trends_button.setCheckable(True)
        self.trends_button.setToolTip("Show live boiler drum control-loop trends")
        self.trends_button.clicked.connect(self.show_trends)

        self.analysis_button = QPushButton("▤\nANALYSIS")
        self.analysis_button.setObjectName("navButton")
        self.analysis_button.setCheckable(True)
        self.analysis_button.setToolTip("Analyze simulation CSV step-response metrics")
        self.analysis_button.clicked.connect(self.show_analysis)

        self.alarms_button = QPushButton("△\nALARMS")
        self.alarms_button.setObjectName("navButton")
        self.alarms_button.setCheckable(True)
        self.alarms_button.setToolTip("Show active alarms and alarm history")
        self.alarms_button.clicked.connect(self.show_alarms)

        self.control_button = QPushButton("PID\nCONTROL")
        self.control_button.setObjectName("navButton")
        self.control_button.setCheckable(True)
        self.control_button.setToolTip("Follow LIC-001 PID and feedforward calculations")
        self.control_button.clicked.connect(self.show_control)

        self._nav_buttons = (
            self.overview_button,
            self.sensors_button,
            self.control_button,
            self.trends_button,
            self.analysis_button,
            self.alarms_button,
        )
        self._active_nav_button = self.overview_button
        layout.addWidget(self.overview_button)
        layout.addWidget(self.sensors_button)
        layout.addWidget(self.control_button)
        layout.addWidget(self.trends_button)
        layout.addWidget(self.analysis_button)
        layout.addWidget(self.alarms_button)
        layout.addStretch()
        module = QLabel("MODULE\nBOILER DRUM\nPHASE 2")
        module.setObjectName("navModule")
        layout.addWidget(module)
        return nav

    def _build_process_area(self):
        panel = QWidget()
        panel.setObjectName("processPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(9)
        section_row = QHBoxLayout()
        section = QLabel("PROCESS MIMIC")
        section.setObjectName("sectionTitle")
        legend = QLabel("WATER → TEAL   ·   STEAM → ROSE")
        legend.setObjectName("mutedLabel")
        section_row.addWidget(section)
        section_row.addStretch()
        section_row.addWidget(legend)
        for label, tooltip, action in (
            ("−", "Zoom out", lambda: self.view.zoom_by(0.8)),
            ("+", "Zoom in to read instrument labels", lambda: self.view.zoom_by(1.25)),
            ("FIT", "Fit the complete process drawing", self._fit_mimic),
        ):
            button = QPushButton(label)
            button.setObjectName("mimicZoom")
            button.setToolTip(tooltip)
            button.clicked.connect(action)
            section_row.addWidget(button)
        layout.addLayout(section_row)
        self.scene = QGraphicsScene(0, 0, SCENE_WIDTH, SCENE_HEIGHT)
        self.scene.setBackgroundBrush(COLOR_BACKGROUND)
        self.tags = build_layout(self.scene)
        content_rect = self.scene.itemsBoundingRect().adjusted(-35, -30, 35, 30)
        self.scene.setSceneRect(content_rect)
        self.view = ZoomGraphicsView(self.scene)
        self.view.setObjectName("mimicView")
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.view, 1)
        metrics = QHBoxLayout()
        metrics.setSpacing(8)
        self.level_metric = MetricTile("Drum level", "500.0 mm")
        self.pressure_metric = MetricTile("Drum pressure", "165.0 bar")
        self.feedwater_metric = MetricTile("Feedwater", "60.0 %")
        self.steam_metric = MetricTile("Steam flow", "60.0 %")
        for tile in (self.level_metric, self.pressure_metric, self.feedwater_metric, self.steam_metric):
            metrics.addWidget(tile, 1)
        layout.addLayout(metrics)
        return panel

    def _build_alarm_banner(self):
        banner = QFrame()
        banner.setObjectName("alarmBanner")
        self.alarm_banner = banner
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(16, 7, 16, 7)
        self.alarm_banner_state = QLabel("✓  SYSTEM NORMAL")
        self.alarm_banner_state.setObjectName("normalState")
        self.alarm_banner_message = QLabel("NO ACTIVE PROCESS ALARMS")
        self.alarm_banner_message.setWordWrap(True)
        self.alarm_banner_message.setObjectName("alarmMessage")
        self.banner_acknowledge = QPushButton("ACKNOWLEDGE")
        self.banner_acknowledge.setObjectName("bannerAcknowledge")
        self.banner_acknowledge.setVisible(False)
        self.banner_acknowledge.clicked.connect(self._acknowledge_banner_alarm)
        self.silence_button = QPushButton("SILENCE")
        self.silence_button.setObjectName("bannerAcknowledge")
        self.silence_button.setToolTip("Silence current alarms without acknowledging or clearing them. New alarms can sound again.")
        self.silence_button.clicked.connect(self._silence_alarms)
        self.status_text = QLabel("SIMULATION READY")
        self.status_text.setObjectName("alarmMessage")
        layout.addWidget(self.alarm_banner_state)
        layout.addWidget(self.alarm_banner_message, 1)
        layout.addWidget(self.banner_acknowledge)
        layout.addWidget(self.silence_button)
        layout.addWidget(self.status_text)
        return banner

    @staticmethod
    def _vertical_line():
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setObjectName("headerSeparator")
        return line

    def show_overview(self):
        self.display_stack.setCurrentWidget(self.overview_page)
        self.page_title.setText("DRUM LEVEL OVERVIEW")
        self._activate_navigation(self.overview_button)

    def show_sensors(self):
        self.display_stack.setCurrentWidget(self.sensor_dashboard)
        self.page_title.setText("FIELD TRANSMITTERS & LIVE TWEAKS")
        self._activate_navigation(self.sensors_button)
        self.sensor_dashboard.refresh(self.engine.sensors.last_snapshot)

    def show_trends(self):
        self.display_stack.setCurrentWidget(self.trend_dashboard)
        self.page_title.setText("DRUM CONTROL LOOP TRENDS")
        self._activate_navigation(self.trends_button)
        self.trend_dashboard.refresh(self.trend_history)

    def show_analysis(self):
        self.display_stack.setCurrentWidget(self.analysis_dashboard)
        self.page_title.setText("SIMULATION DATA ANALYSIS")
        self._activate_navigation(self.analysis_button)

    def show_control(self):
        self.display_stack.setCurrentWidget(self.control_dashboard)
        self.page_title.setText("DRUM LEVEL CONTROL LOGIC")
        self._activate_navigation(self.control_button)
        self._refresh_control_display()

    def _refresh_control_display(self):
        if self.display_stack.currentWidget() is self.control_dashboard:
            self.control_dashboard.refresh(
                self.engine.last_control_sample,
                self.timer.isActive(),
                self.engine.controller.setpoint_mm,
                self.engine.drum.steam_demand_pct,
            )

    def show_alarms(self):
        self.display_stack.setCurrentWidget(self.alarm_dashboard)
        self.page_title.setText("PROCESS ALARM SUMMARY")
        self._activate_navigation(self.alarms_button)
        self._refresh_alarm_dashboard()

    def _activate_navigation(self, active_button):
        self._active_nav_button = active_button
        self._refresh_navigation()

    def _refresh_navigation(self):
        unacknowledged = len(self.alarm_manager.unacknowledged_alarms)
        alarm_icon = f"△ {unacknowledged}" if unacknowledged else "△"
        self.alarms_button.setText(f"{alarm_icon}\nALARMS")
        self.alarms_button.setToolTip(
            f"{unacknowledged} unacknowledged alarm(s)"
            if unacknowledged
            else "Show active alarms and alarm history"
        )

        for button in self._nav_buttons:
            button.setChecked(button is self._active_nav_button)
            if button is self._active_nav_button:
                object_name = "navActive"
            elif button is self.alarms_button and unacknowledged:
                object_name = "navAlarm"
            else:
                object_name = "navButton"
            if button.objectName() != object_name:
                button.setObjectName(object_name)
                self._repolish(button)

    def _record_trend_sample(self, snapshot, sensor_snap=None):
        self.trend_history.append(
            time_seconds=self.elapsed_seconds,
            snapshot=snapshot,
            setpoint_mm=self.engine.controller.setpoint_mm,
            valve_position_pct=self.engine.valve.position_pct,
        )
        if self.display_stack.currentWidget() is self.trend_dashboard:
            self.trend_dashboard.refresh(self.trend_history)

    def _clear_trend_history(self):
        self.trend_history.clear()
        snap = self.engine.drum.snapshot()
        self._record_trend_sample(snap, self.engine.sensors.last_snapshot)
        self.trend_dashboard.refresh(self.trend_history)

    def _connect_commands(self):
        self.faceplate.level_setpoint.valueChanged.connect(self.engine.set_level_setpoint)
        self.faceplate.steam_demand.valueChanged.connect(self.engine.set_steam_demand)
        self.faceplate.level_setpoint.valueChanged.connect(self._refresh_operator_values)
        self.faceplate.steam_demand.valueChanged.connect(self._refresh_operator_values)
        self.fault_tag_combo.currentIndexChanged.connect(self._sync_fault_combo_to_tag)
        self.fault_mode_combo.currentIndexChanged.connect(self._apply_selected_fault)
        self.sensor_dashboard.sensor_fault_requested.connect(self._apply_card_fault)
        self.sensor_dashboard.blowdown_changed.connect(self.engine.set_blowdown)
        self.sensor_dashboard.kp_scale_changed.connect(self.engine.set_kp_multiplier)
        self.start_button.clicked.connect(self.start_simulation)
        self.stop_button.clicked.connect(self.stop_simulation)

    def _sync_fault_combo_to_tag(self):
        tag = self.fault_tag_combo.currentData()
        tx = self.engine.sensors.by_tag().get(tag)
        if tx is None:
            return
        idx = self.fault_mode_combo.findData(tx.fault)
        if idx >= 0 and idx != self.fault_mode_combo.currentIndex():
            self.fault_mode_combo.blockSignals(True)
            self.fault_mode_combo.setCurrentIndex(idx)
            self.fault_mode_combo.blockSignals(False)

    def _apply_selected_fault(self):
        tag = self.fault_tag_combo.currentData()
        fault = self.fault_mode_combo.currentData()
        tx = self.engine.sensors.by_tag().get(tag)
        if tx is None or fault is None:
            return
        if fault is SensorFault.BIAS:
            tx.set_fault(fault, bias=35.0 if tag == "LT-001" else 5.0)
        elif fault is SensorFault.DRIFT:
            tx.set_fault(fault, drift_per_sec=1.5 if tag == "LT-001" else 0.25)
        else:
            tx.set_fault(fault)
        self.sensor_dashboard.sync_suite(self.engine.sensors)
        snap = self.engine.drum.snapshot()
        sensor_snap = self.engine.read_sensors(snap, self.engine.valve.flow)
        self._evaluate_alarms(sensor_snap)
        self._update_display(snap, sensor_snap)

    def _apply_card_fault(self, tag: str, fault: SensorFault, bias: float, noise_std: float):
        tx = self.engine.sensors.by_tag().get(tag)
        if tx is None:
            return
        if fault is SensorFault.DRIFT:
            tx.set_fault(fault, bias=bias, drift_per_sec=1.5 if tag == "LT-001" else 0.25, noise_std=noise_std or None)
        else:
            tx.set_fault(fault, bias=bias, noise_std=noise_std if noise_std > 0 else None)
        if self.fault_tag_combo.currentData() == tag:
            self._sync_fault_combo_to_tag()
        snap = self.engine.drum.snapshot()
        sensor_snap = self.engine.read_sensors(snap, self.engine.valve.flow)
        self._evaluate_alarms(sensor_snap)
        self._update_display(snap, sensor_snap)

    def _evaluate_alarms(self, sensor_snap):
        alarm_lvl = (
            sensor_snap.level.measured_value
            if sensor_snap and sensor_snap.level.is_valid
            else self.engine.drum.level_mm
        )
        self.alarm_manager.update_drum_level(alarm_lvl, self.elapsed_seconds)
        self.alarm_manager.update_sensor_faults(sensor_snap, self.elapsed_seconds)

    def _refresh_operator_values(self, *_args):
        snap = self.engine.drum.snapshot()
        self._update_display(snap, self.engine.sensors.last_snapshot)

    def start_simulation(self):
        if self.timer.isActive():
            return
        self.timer.start()
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.run_badge.setText("●  RUNNING")
        self.run_badge.setObjectName("runningBadge")
        self._repolish(self.run_badge)
        self.status_text.setText("LIVE SIMULATION RUNNING")
        self.simulation_hint.setText("Live · process values and trends are updating")
        self._refresh_control_display()

    def stop_simulation(self):
        if not self.timer.isActive():
            return
        self.timer.stop()
        self.start_button.setEnabled(True)
        self.start_button.setText("▶  RESUME")
        self.stop_button.setEnabled(False)
        self.run_badge.setText("●  PAUSED")
        self.run_badge.setObjectName("stoppedBadge")
        self._repolish(self.run_badge)
        self.status_text.setText("SIMULATION PAUSED")
        self.simulation_hint.setText("Paused · process values and simulation time are frozen")
        self._refresh_control_display()

    def _simulation_tick(self):
        snapshot = self.engine.step()
        self.elapsed_seconds += self.engine.dt
        sensor_snap = self.engine.sensors.last_snapshot
        self._evaluate_alarms(sensor_snap)
        self._update_display(snapshot, sensor_snap)
        self._record_trend_sample(snapshot, sensor_snap)

    def _update_display(self, snapshot, sensor_snap=None):
        valve_position = self.engine.valve.position_pct
        setpoint = self.engine.controller.setpoint_mm

        lvl_val = sensor_snap.level.measured_value if sensor_snap else snapshot.level_mm
        pres_val = sensor_snap.pressure.measured_value if sensor_snap else snapshot.pressure_bar
        temp_val = sensor_snap.temperature.measured_value if sensor_snap else snapshot.temperature_c
        fw_val = sensor_snap.feedwater_flow.measured_value if sensor_snap else snapshot.feedwater_flow
        sf_val = sensor_snap.steam_flow.measured_value if sensor_snap else snapshot.steam_flow

        values = {
            "level": _fmt_num(lvl_val, 1),
            "pressure": _fmt_num(pres_val, 1),
            "temperature": _fmt_num(temp_val, 1),
            "feedwater": _fmt_num(fw_val, 1),
            "steam_demand": f"{snapshot.steam_demand_pct:.1f}",
            "steam_flow": _fmt_num(sf_val, 1),
            "valve": f"{valve_position:.1f}",
        }
        for tag_name, value in values.items():
            self.tags[tag_name].set_value(value)

        visual_lvl = lvl_val if math.isfinite(lvl_val) else snapshot.level_mm
        if "drum_visual" in self.tags:
            self.tags["drum_visual"].set_level(visual_lvl)
            self.tags["drum_visual"].set_setpoint(setpoint)

        alarm_priority = self._highest_active_alarm_priority()
        self.faceplate.update_values(
            lvl_val,
            setpoint,
            valve_position,
            alarm_priority,
        )
        self.tags["level"].set_alarm_priority(alarm_priority)
        if "drum_visual" in self.tags:
            self.tags["drum_visual"].set_alarm_priority(alarm_priority)

        self.level_metric.set_value(f"{_fmt_num(lvl_val, 1)} mm")
        self.pressure_metric.set_value(f"{_fmt_num(pres_val, 1)} bar")
        self.feedwater_metric.set_value(f"{_fmt_num(fw_val, 1)} %")
        self.steam_metric.set_value(f"{_fmt_num(sf_val, 1)} %")

        total = int(self.elapsed_seconds)
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        self.sim_time.setText(f"SIM  {hours:02d}:{minutes:02d}:{seconds:02d}")
        self.sensor_dashboard.refresh(sensor_snap)
        self.sensor_dashboard.set_loop_context(setpoint, valve_position)
        self._update_alarm_display()
        self._refresh_control_display()

    def _highest_active_alarm_priority(self):
        active = self.alarm_manager.active_alarms
        if not active:
            return None
        return max(alarm.definition.priority for alarm in active)

    def _update_alarm_display(self):
        active = self.alarm_manager.active_alarms
        unacknowledged = self.alarm_manager.unacknowledged_alarms
        highest = self.alarm_manager.highest_priority_alarm
        self.alarm_sound.update(active)
        self.silence_button.setVisible(bool(unacknowledged))
        self.silence_button.setText("SILENCED" if self.alarm_sound.silenced else "SILENCE")
        self.silence_button.setEnabled(not self.alarm_sound.silenced)

        self.alarm_count.setText(
            f"ALARMS  {len(active)}"
            + (f"  |  UNACK {len(unacknowledged)}" if unacknowledged else "")
        )

        if highest is None:
            self.alarm_banner.setObjectName("alarmBanner")
            self.alarm_banner_state.setObjectName("normalState")
            self.alarm_banner_state.setText("✓  SYSTEM NORMAL")
            self.alarm_banner_message.setText("NO ACTIVE PROCESS ALARMS")
            self.banner_acknowledge.setVisible(False)
            self.alarm_count.setObjectName("headerMeta")
        else:
            critical = highest.definition.priority is AlarmPriority.CRITICAL
            acknowledged = highest.acknowledged
            self.alarm_banner.setObjectName(
                "alarmBannerCritical" if critical else "alarmBannerWarning"
            )
            self.alarm_banner_state.setObjectName(
                "criticalState" if critical else "warningState"
            )
            state_text = "ACKNOWLEDGED" if acknowledged else "UNACKNOWLEDGED"
            priority_text = "CRITICAL" if critical else "WARNING"
            self.alarm_banner_state.setText(f"!  {priority_text} — {state_text}")
            self.alarm_banner_message.setText(
                f"{highest.definition.tag}  {highest.definition.message}  "
                f"{highest.value:.1f} {highest.definition.unit}"
            )
            self.banner_acknowledge.setVisible(not acknowledged)
            active_priority = self._highest_active_alarm_priority()
            self.alarm_count.setObjectName(
                "headerAlarmCritical"
                if active_priority is AlarmPriority.CRITICAL
                else "headerAlarmWarning"
            )

        for widget in (
            self.alarm_banner,
            self.alarm_banner_state,
            self.alarm_count,
        ):
            self._repolish(widget)

        self._refresh_navigation()
        self._refresh_alarm_dashboard()

    def _refresh_alarm_dashboard(self):
        self.alarm_dashboard.refresh(
            records=self.alarm_manager.records,
            active_count=len(self.alarm_manager.active_alarms),
            unacknowledged_count=len(self.alarm_manager.unacknowledged_alarms),
        )

    def _acknowledge_alarm(self, event_id):
        if self.alarm_manager.acknowledge(event_id):
            self._update_alarm_display()

    def _silence_alarms(self):
        self.alarm_sound.silence()
        self._update_alarm_display()

    def _acknowledge_all_alarms(self):
        if self.alarm_manager.acknowledge_all():
            self._update_alarm_display()

    def _acknowledge_banner_alarm(self):
        alarm = self.alarm_manager.highest_priority_alarm
        if alarm is not None:
            self._acknowledge_alarm(alarm.event_id)

    def _fit_mimic(self):
        self.view.fit_diagram()

    def closeEvent(self, event):
        self.timer.stop()
        self.alarm_sound.stop()
        super().closeEvent(event)

    @staticmethod
    def _repolish(widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _apply_theme(self):
        self.setStyleSheet(
            STYLESHEET + TREND_STYLESHEET + ALARM_STYLESHEET + CONTROL_STYLESHEET + SENSOR_STYLESHEET
        )


STYLESHEET = """
* { font-family: "Segoe UI"; }
#appRoot, QMainWindow { background: #f3f6f8; color: #183247; }
#topHeader { background: #ffffff; border-bottom: 1px solid #dbe3e9; }
#simulationBar { background: #f8fafb; border-bottom: 1px solid #dbe3e9; }
#brandMark { color: #ffffff; background: #167e8b; border-radius: 6px; font-weight: 800; font-size: 14px; padding: 7px 11px; }
#unitTitle { color: #183247; font-weight: 750; font-size: 14px; letter-spacing: 0.5px; }
#pageTitle { color: #647789; font-size: 12px; font-weight: 600; }
#headerMeta { color: #536a7b; font-family: Consolas; font-weight: 600; padding: 5px 8px; }
#headerAlarmWarning { color: #81540c; background: #fff4dc; border: 1px solid #efd39b; border-radius: 5px; font-family: Consolas; font-weight: 800; padding: 5px 8px; }
#headerAlarmCritical { color: #9e2932; background: #fdebed; border: 1px solid #efb8bd; border-radius: 5px; font-family: Consolas; font-weight: 800; padding: 5px 8px; }
#runningBadge { color: #216b3d; background: #e8f5ec; border: 1px solid #c8e5d0; border-radius: 5px; padding: 5px 9px; font-weight: 700; }
#stoppedBadge { color: #536575; background: #eef2f5; border: 1px solid #d8e1e7; border-radius: 5px; padding: 5px 9px; font-weight: 700; }
#headerSeparator, #separator { color: #dbe3e9; background: #dbe3e9; }
#navigation { background: #ffffff; border-right: 1px solid #dbe3e9; }
#navButton, #navActive, #navAlarm { min-height: 62px; color: #617486; background: transparent; border: 1px solid transparent; border-radius: 7px; font-size: 10px; font-weight: 700; }
#navButton:hover { color: #183247; background: #f1f6f8; }
#navActive { color: #126d78; background: #e7f3f4; border: 1px solid #cce5e7; border-left: 3px solid #167e8b; }
#navAlarm { color: #81540c; background: #fff5e4; border: 1px solid #f0ddb5; border-left: 3px solid #c18a28; }
#navModule { color: #738597; font-family: Consolas; font-size: 9px; }
#processPanel { background: #f3f6f8; }
#sectionTitle, #eyebrow, #fieldCaption { color: #2d6471; font-size: 10px; font-weight: 800; letter-spacing: 0.8px; }
#mutedLabel { color: #647789; font-size: 11px; }
#mimicView { background: #1e2227; border: 1px solid #d0dbe2; border-radius: 8px; }
#mimicZoom { color: #385265; background: #ffffff; border: 1px solid #d3dee5; border-radius: 5px; min-width: 26px; padding: 4px 7px; font-weight: 700; }
#mimicZoom:hover { color: #126d78; border-color: #7ab9c0; background: #f4fafb; }
#faceplate { background: #ffffff; border-left: 1px solid #dbe3e9; }
#faceplateTitle { color: #183247; font-family: Consolas; font-size: 22px; font-weight: 700; }
#autoBadge { color: #216b3d; background: #eaf5ed; border: 1px solid #c9e4d0; border-radius: 5px; padding: 4px 9px; font-weight: 800; }
#valueCaption { color: #607588; font-size: 9px; font-weight: 700; }
#faceplateValue { color: #183247; background: #f7f9fa; border: 1px solid #dbe3e9; border-radius: 5px; font-family: Consolas; font-size: 15px; font-weight: 700; padding: 9px 2px; }
#faceplatePVNormal, #faceplatePVWarning, #faceplatePVCritical { font-family: Consolas; font-size: 20px; font-weight: 700; padding: 8px 2px; border-radius: 5px; }
#faceplatePVNormal { color: #183247; background: #f7f9fa; border: 1px solid #dbe3e9; }
#faceplatePVWarning { color: #81540c; background: #fff4dc; border: 2px solid #d9ae5c; }
#faceplatePVCritical { color: #9e2932; background: #fdebed; border: 2px solid #d97981; }
#deviationNormal { color: #286b43; background: #edf7ef; border-left: 3px solid #63a876; border-radius: 4px; padding: 8px; font-family: Consolas; }
#deviationWarning { color: #81540c; background: #fff4dc; border-left: 3px solid #c18a28; border-radius: 4px; padding: 8px; font-family: Consolas; }
#operatorInput { color: #183247; background: #ffffff; border: 1px solid #cbd7df; border-radius: 5px; padding: 8px; font-family: Consolas; font-size: 13px; selection-background-color: #b9e0e3; }
#operatorInput:focus { border: 1px solid #318d98; }
#faceplateNote { color: #566c7d; background: #f5f8fa; border-left: 2px solid #86b9c0; border-radius: 4px; padding: 10px; font-size: 11px; }
#trackingLabel { color: #287348; font-size: 9px; font-weight: 700; }
#saturationLabel { color: #81540c; background: #fff4dc; border-left: 3px solid #c18a28; border-radius: 4px; padding: 8px; font-size: 9px; font-weight: 800; }
#metricTile { background: #ffffff; border: 1px solid #dbe3e9; border-radius: 7px; }
#metricCaption { color: #647789; font-size: 9px; font-weight: 700; letter-spacing: 0.4px; }
#metricValue { color: #183247; font-family: Consolas; font-size: 14px; font-weight: 700; }
#alarmBanner { background: #ffffff; border-top: 1px solid #dbe3e9; }
#alarmBannerWarning { background: #fff8e9; border-top: 2px solid #c18a28; }
#alarmBannerCritical { background: #fff0f1; border-top: 2px solid #c3424c; }
#normalState { color: #287348; font-weight: 800; }
#warningState { color: #81540c; font-weight: 800; }
#criticalState { color: #9e2932; font-weight: 800; }
#alarmMessage { color: #536a7b; font-family: Consolas; font-size: 10px; }
#bannerAcknowledge { color: #385265; background: #ffffff; border: 1px solid #cbd7df; border-radius: 5px; padding: 5px 10px; font-size: 9px; font-weight: 800; }
#bannerAcknowledge:hover { color: #126d78; border-color: #7ab9c0; background: #f4fafb; }
QStatusBar { color: #647789; background: #ffffff; border-top: 1px solid #dbe3e9; min-height: 34px; }
#floatingControls { background: transparent; }
#startButton, #stopButton { min-width: 90px; min-height: 30px; border-radius: 5px; padding: 5px 12px; font-weight: 700; }
#startButton { color: #ffffff; background: #167e8b; border: 1px solid #167e8b; }
#startButton:hover { background: #126d78; border-color: #126d78; }
#stopButton { color: #9e2932; background: #fff0f1; border: 1px solid #e9c3c6; }
#stopButton:hover { background: #fdebed; border-color: #d97981; }
#startButton:disabled, #stopButton:disabled, QPushButton:disabled { color: #98a7b2; background: #edf1f4; border-color: #dbe3e9; }
QToolTip { color: #183247; background: #ffffff; border: 1px solid #cbd7df; padding: 5px; }
"""


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()
