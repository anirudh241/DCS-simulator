"""Sophisticated telemetry cockpit, radial loop diagram, and live process/control tweaks."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from models.sensor import BoilerSensorSuite, ProcessSensorSnapshot, SensorFault


class LoopTopologyDiagram(QWidget):
    """Radial P&ID/control loop diagram showing drum level, sensor PV, valve, and blowdown."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("loopDiagram")
        self.setMinimumHeight(230)
        self.setMaximumHeight(260)

        self.true_level = 500.0
        self.meas_level: float | None = 500.0
        self.setpoint = 500.0
        self.valve_pct = 60.0
        self.blowdown_pct = 0.0
        self.kp_mult = 1.0
        self.lt_fault = SensorFault.NORMAL

    def update_state(
        self,
        *,
        true_level: float,
        meas_level: float | None,
        setpoint: float,
        valve_pct: float,
        blowdown_pct: float,
        kp_mult: float,
        lt_fault: SensorFault,
    ):
        self.true_level = true_level
        self.meas_level = meas_level
        self.setpoint = setpoint
        self.valve_pct = valve_pct
        self.blowdown_pct = blowdown_pct
        self.kp_mult = kp_mult
        self.lt_fault = lt_fault
        self.update()

    def _norm_lvl(self, val: float) -> float:
        return max(0.0, min(1.0, (val - 300.0) / 400.0))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(6, 6, -6, -6)
        p.setPen(QPen(QColor("#263241"), 1))
        p.setBrush(QColor("#131820"))
        p.drawRoundedRect(rect, 10, 10)

        cx = rect.center().x()
        cy = rect.center().y() + 6
        orbit_rx = max(150.0, rect.width() * 0.34)
        orbit_ry = max(62.0, rect.height() * 0.31)

        # Orbit ring
        p.setPen(QPen(QColor("#24303e"), 1.5, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), orbit_rx, orbit_ry)

        # Nodes around the drum: Top-Left (LT-001), Top-Right (LIC-001),
        # Bottom-Right (FCV-001), Bottom-Left (Blowdown)
        nodes = {
            "sensor": QPointF(cx - orbit_rx * 0.86, cy - orbit_ry * 0.52),
            "pid": QPointF(cx + orbit_rx * 0.86, cy - orbit_ry * 0.52),
            "valve": QPointF(cx + orbit_rx * 0.86, cy + orbit_ry * 0.52),
            "blowdown": QPointF(cx - orbit_rx * 0.86, cy + orbit_ry * 0.52),
        }

        fault_active = self.lt_fault is not SensorFault.NORMAL
        sensor_color = QColor("#fb7185") if self.lt_fault is SensorFault.BAD_SIGNAL else (
            QColor("#f59e0b") if fault_active else QColor("#38bdf8")
        )
        valve_width = 2.0 + (self.valve_pct / 100.0) * 4.0
        bd_color = QColor("#fb7185") if self.blowdown_pct > 5.0 else (
            QColor("#f59e0b") if self.blowdown_pct > 0.0 else QColor("#475569")
        )

        # Flow / signal connections
        p.setPen(QPen(sensor_color, 2.5))
        p.drawLine(QPointF(cx - 46, cy - 10), nodes["sensor"])

        p.setPen(QPen(sensor_color, 2.0))
        p.drawLine(nodes["sensor"], nodes["pid"])

        p.setPen(QPen(QColor("#38bdf8"), 2.0))
        p.drawLine(nodes["pid"], nodes["valve"])

        p.setPen(QPen(QColor("#34d399"), valve_width))
        p.drawLine(nodes["valve"], QPointF(cx + 46, cy + 12))

        p.setPen(QPen(bd_color, 1.5 + self.blowdown_pct * 0.15))
        p.drawLine(QPointF(cx - 46, cy + 12), nodes["blowdown"])

        # Central Drum Vessel with live liquid fill & setpoint marker
        drum_rect = QRectF(cx - 52, cy - 46, 104, 92)
        p.setPen(QPen(QColor("#4b5d73"), 2))
        p.setBrush(QColor("#0e1319"))
        p.drawRoundedRect(drum_rect, 18, 18)

        fill_frac = self._norm_lvl(self.true_level)
        inner = drum_rect.adjusted(5, 5, -5, -5)
        liq_h = inner.height() * fill_frac
        liq_rect = QRectF(inner.left(), inner.bottom() - liq_h, inner.width(), liq_h)
        grad = QLinearGradient(liq_rect.topLeft(), liq_rect.bottomLeft())
        grad.setColorAt(0.0, QColor("#38bdf8"))
        grad.setColorAt(1.0, QColor("#0284c7"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(liq_rect, 10, 10)

        # Setpoint line
        sp_y = inner.bottom() - inner.height() * self._norm_lvl(self.setpoint)
        p.setPen(QPen(QColor("#fbbf24"), 1.8, Qt.PenStyle.DotLine))
        p.drawLine(QPointF(inner.left() - 3, sp_y), QPointF(inner.right() + 3, sp_y))

        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.setPen(QColor("#f8fafc"))
        p.drawText(drum_rect.adjusted(0, -14, 0, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, "DRUM")
        p.drawText(drum_rect.adjusted(0, 0, 0, -10), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, f"{self.true_level:.0f}mm")

        # Draw satellite nodes
        meas_str = "BAD" if (self.meas_level is None or not math.isfinite(self.meas_level)) else f"{self.meas_level:.0f}mm"
        self._draw_node(p, nodes["sensor"], "LT-001", f"{meas_str} · {self.lt_fault.value}", sensor_color)
        self._draw_node(p, nodes["pid"], "LIC-001", f"Kp {self.kp_mult:.2f}×", QColor("#a78bfa"))
        self._draw_node(p, nodes["valve"], "FCV-001", f"CMD {self.valve_pct:.0f}%", QColor("#34d399"))
        self._draw_node(p, nodes["blowdown"], "BLOWDOWN", f"DRAIN {self.blowdown_pct:.1f}%", bd_color)

    @staticmethod
    def _draw_node(painter: QPainter, center: QPointF, title: str, subtitle: str, accent: QColor):
        box = QRectF(center.x() - 68, center.y() - 22, 136, 44)
        painter.setPen(QPen(accent, 1.5))
        painter.setBrush(QColor("#18202a"))
        painter.drawRoundedRect(box, 8, 8)

        painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        painter.setPen(accent)
        painter.drawText(box.adjusted(6, 4, -6, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, title)

        painter.setFont(QFont("Consolas", 8))
        painter.setPen(QColor("#e2e8f0"))
        painter.drawText(box.adjusted(6, 0, -6, -4), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, subtitle)


class DualValueBar(QWidget):
    """Visualizes True vs. Measured value across a transmitter's range."""

    def __init__(self, min_val: float, max_val: float, parent=None):
        super().__init__(parent)
        self.min_val = float(min_val)
        self.max_val = float(max_val)
        self.true_val: float | None = None
        self.meas_val: float | None = None
        self.is_bad = False
        self.setMinimumHeight(28)
        self.setMaximumHeight(30)

    def set_values(self, true_val: float | None, meas_val: float | None, is_bad: bool = False):
        self.true_val = true_val
        self.meas_val = meas_val
        self.is_bad = is_bad
        self.update()

    def _norm(self, val: float) -> float:
        span = max(1e-9, self.max_val - self.min_val)
        return max(0.0, min(1.0, (val - self.min_val) / span))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 3, -1, -3)

        painter.setPen(QPen(QColor("#2c3847"), 1))
        painter.setBrush(QColor("#10151c"))
        painter.drawRoundedRect(rect, 6, 6)

        if self.is_bad:
            painter.setPen(QColor("#fb7185"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "SIGNAL DROPOUT (BAD)")
            return

        if self.meas_val is not None and math.isfinite(self.meas_val):
            mx = rect.left() + self._norm(self.meas_val) * rect.width()
            w = max(8, int(mx - rect.left()))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(245, 158, 11, 140))
            painter.drawRoundedRect(rect.left() + 1, rect.top() + 4, max(6, w - 2), rect.height() - 8, 4, 4)
            painter.setPen(QPen(QColor("#fbbf24"), 2))
            painter.drawLine(int(mx), rect.top() + 1, int(mx), rect.bottom() - 1)

        if self.true_val is not None and math.isfinite(self.true_val):
            tx = rect.left() + self._norm(self.true_val) * rect.width()
            painter.setPen(QPen(QColor("#38bdf8"), 2.5))
            painter.drawLine(int(tx), rect.top(), int(tx), rect.bottom())


class SensorCard(QFrame):
    """Card for one transmitter with live visual bars and fault/bias/noise tweaks."""

    fault_changed = Signal(str, SensorFault, float, float)

    def __init__(self, tag: str, label: str, unit: str, min_val: float, max_val: float, parent=None):
        super().__init__(parent)
        self.tag = tag
        self.unit = unit
        self.setObjectName("sensorCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        top = QHBoxLayout()
        title = QLabel(f"{tag} · {label}")
        title.setObjectName("sensorTitle")
        self.badge = QLabel("NORMAL")
        self.badge.setObjectName("sensorOkBadge")
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.badge)
        layout.addLayout(top)

        nums = QHBoxLayout()
        self.true_lbl = QLabel("TRUE: --")
        self.true_lbl.setObjectName("sensorMono")
        self.meas_lbl = QLabel("PV: --")
        self.meas_lbl.setObjectName("sensorMonoBright")
        self.err_lbl = QLabel("Δ: --")
        self.err_lbl.setObjectName("sensorMono")
        nums.addWidget(self.true_lbl)
        nums.addWidget(self.meas_lbl)
        nums.addStretch()
        nums.addWidget(self.err_lbl)
        layout.addLayout(nums)

        self.bar = DualValueBar(min_val, max_val)
        layout.addWidget(self.bar)

        legend = QLabel("Cyan marker = True process · Amber bar/line = Measured PV")
        legend.setObjectName("sensorHint")
        layout.addWidget(legend)

        controls = QGridLayout()
        controls.setHorizontalSpacing(8)
        controls.setVerticalSpacing(6)

        mode_lbl = QLabel("MODE")
        mode_lbl.setObjectName("sensorMiniCaption")
        self.mode_combo = QComboBox()
        self.mode_combo.setObjectName("trendWindow")
        for f in SensorFault:
            self.mode_combo.addItem(f.value, f)

        bias_lbl = QLabel("BIAS")
        bias_lbl.setObjectName("sensorMiniCaption")
        self.bias_slider = QSlider(Qt.Orientation.Horizontal)
        self.bias_slider.setRange(-100, 100)
        self.bias_slider.setValue(0)
        self.bias_val_lbl = QLabel("+0.0")
        self.bias_val_lbl.setObjectName("sensorMiniVal")

        noise_lbl = QLabel("NOISE")
        noise_lbl.setObjectName("sensorMiniCaption")
        self.noise_slider = QSlider(Qt.Orientation.Horizontal)
        self.noise_slider.setRange(0, 50)
        self.noise_slider.setValue(0)
        self.noise_val_lbl = QLabel("0.0")
        self.noise_val_lbl.setObjectName("sensorMiniVal")

        clear_btn = QPushButton("CLEAR")
        clear_btn.setObjectName("mimicZoom")
        clear_btn.clicked.connect(self.reset_controls)

        controls.addWidget(mode_lbl, 0, 0)
        controls.addWidget(self.mode_combo, 0, 1, 1, 2)
        controls.addWidget(clear_btn, 0, 3)

        controls.addWidget(bias_lbl, 1, 0)
        controls.addWidget(self.bias_slider, 1, 1, 1, 2)
        controls.addWidget(self.bias_val_lbl, 1, 3)

        controls.addWidget(noise_lbl, 2, 0)
        controls.addWidget(self.noise_slider, 2, 1, 1, 2)
        controls.addWidget(self.noise_val_lbl, 2, 3)

        layout.addLayout(controls)

        self.mode_combo.currentIndexChanged.connect(self._emit_change)
        self.bias_slider.valueChanged.connect(self._on_slider_change)
        self.noise_slider.valueChanged.connect(self._on_slider_change)

    def _bias_scale(self) -> float:
        return 0.5 if self.tag == "LT-001" else (0.1 if self.tag == "PT-001" else 0.25)

    def _noise_scale(self) -> float:
        return 0.2 if self.tag == "LT-001" else 0.05

    def current_bias(self) -> float:
        return round(self.bias_slider.value() * self._bias_scale(), 2)

    def current_noise(self) -> float:
        return round(self.noise_slider.value() * self._noise_scale(), 2)

    def _on_slider_change(self):
        self.bias_val_lbl.setText(f"{self.current_bias():+.1f}")
        self.noise_val_lbl.setText(f"{self.current_noise():.1f}")
        if self.current_bias() != 0.0 and self.mode_combo.currentData() is SensorFault.NORMAL:
            self._set_mode_silent(SensorFault.BIAS)
        elif self.current_noise() > 0.0 and self.mode_combo.currentData() is SensorFault.NORMAL:
            self._set_mode_silent(SensorFault.NOISY)
        self._emit_change()

    def _set_mode_silent(self, fault: SensorFault):
        idx = self.mode_combo.findData(fault)
        if idx >= 0:
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentIndex(idx)
            self.mode_combo.blockSignals(False)

    def _emit_change(self):
        fault = self.mode_combo.currentData() or SensorFault.NORMAL
        self.fault_changed.emit(self.tag, fault, self.current_bias(), self.current_noise())

    def reset_controls(self):
        self.bias_slider.blockSignals(True)
        self.noise_slider.blockSignals(True)
        self.bias_slider.setValue(0)
        self.noise_slider.setValue(0)
        self.bias_val_lbl.setText("+0.0")
        self.noise_val_lbl.setText("0.0")
        self.bias_slider.blockSignals(False)
        self.noise_slider.blockSignals(False)
        self._set_mode_silent(SensorFault.NORMAL)
        self.fault_changed.emit(self.tag, SensorFault.NORMAL, 0.0, 0.0)

    def sync_from_transmitter(self, fault: SensorFault):
        self._set_mode_silent(fault)

    def update_reading(self, reading):
        if reading is None:
            return
        is_bad = reading.fault is SensorFault.BAD_SIGNAL or not math.isfinite(reading.measured_value)
        self.true_lbl.setText(f"TRUE: {reading.true_value:.1f} {self.unit}")
        if is_bad:
            self.meas_lbl.setText("PV: BAD")
            self.err_lbl.setText("Δ: BAD")
            self.bar.set_values(reading.true_value, None, is_bad=True)
        else:
            delta = reading.measured_value - reading.true_value
            self.meas_lbl.setText(f"PV: {reading.measured_value:.1f} {self.unit}")
            self.err_lbl.setText(f"Δ: {delta:+.1f}")
            self.bar.set_values(reading.true_value, reading.measured_value, is_bad=False)

        self.badge.setText(reading.fault.value)
        badge_obj = "sensorOkBadge" if reading.fault is SensorFault.NORMAL else "sensorFaultBadge"
        if self.badge.objectName() != badge_obj:
            self.badge.setObjectName(badge_obj)
            self.badge.style().unpolish(self.badge)
            self.badge.style().polish(self.badge)


class SensorDashboard(QWidget):
    """Comprehensive sensor cockpit, radial loop view, and interactive tweaks."""

    sensor_fault_requested = Signal(str, SensorFault, float, float)
    blowdown_changed = Signal(float)
    kp_scale_changed = Signal(float)

    def __init__(self):
        super().__init__()
        self.setObjectName("sensorDashboard")
        self._latest_snapshot: ProcessSensorSnapshot | None = None
        self._setpoint = 500.0
        self._valve_pct = 60.0

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("TELEMETRY COCKPIT · LOOP TOPOLOGY & LIVE TWEAKS")
        title.setObjectName("sectionTitle")
        self.summary_lbl = QLabel("0 ACTIVE FAULTS")
        self.summary_lbl.setObjectName("sensorSummary")

        for preset_name, action in (
            ("NOMINAL", self.reset_all),
            ("LT-001 +40mm BIAS", self._preset_bias),
            ("LT-001 DROPOUT", self._preset_dropout),
            ("BLOWDOWN SURGE", self._preset_blowdown),
        ):
            btn = QPushButton(preset_name)
            btn.setObjectName("presetButton")
            btn.clicked.connect(action)
            header.addWidget(btn)

        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.summary_lbl)
        root.addLayout(header)

        self.loop_diagram = LoopTopologyDiagram()
        root.addWidget(self.loop_diagram)

        # Interactive process & control tweaks
        tweaks = QFrame()
        tweaks.setObjectName("tweakPanel")
        tweak_grid = QGridLayout(tweaks)
        tweak_grid.setContentsMargins(14, 10, 14, 10)
        tweak_grid.setHorizontalSpacing(14)
        tweak_grid.setVerticalSpacing(6)

        tweak_heading = QLabel("LIVE PROCESS & CONTROL TWEAKS")
        tweak_heading.setObjectName("eyebrow")
        tweak_grid.addWidget(tweak_heading, 0, 0, 1, 4)

        bd_lbl = QLabel("DRUM BLOWDOWN / DRAIN")
        bd_lbl.setObjectName("sensorMiniCaption")
        self.bd_slider = QSlider(Qt.Orientation.Horizontal)
        self.bd_slider.setRange(0, 200)
        self.bd_slider.setValue(0)
        self.bd_val = QLabel("0.0 %")
        self.bd_val.setObjectName("sensorMonoBright")
        self.bd_bar = DualValueBar(0.0, 25.0)

        kp_lbl = QLabel("LIC-001 Kp GAIN SCALE")
        kp_lbl.setObjectName("sensorMiniCaption")
        self.kp_slider = QSlider(Qt.Orientation.Horizontal)
        self.kp_slider.setRange(50, 250)
        self.kp_slider.setValue(100)
        self.kp_val = QLabel("1.00×")
        self.kp_val.setObjectName("sensorMonoBright")
        self.kp_bar = DualValueBar(0.0, 2.5)

        tweak_grid.addWidget(bd_lbl, 1, 0)
        tweak_grid.addWidget(self.bd_slider, 1, 1)
        tweak_grid.addWidget(self.bd_val, 1, 2)
        tweak_grid.addWidget(self.bd_bar, 1, 3)

        tweak_grid.addWidget(kp_lbl, 2, 0)
        tweak_grid.addWidget(self.kp_slider, 2, 1)
        tweak_grid.addWidget(self.kp_val, 2, 2)
        tweak_grid.addWidget(self.kp_bar, 2, 3)

        self.bd_bar.set_values(0.0, 0.0)
        self.kp_bar.set_values(1.0, 1.0)

        self.bd_slider.valueChanged.connect(self._on_blowdown)
        self.kp_slider.valueChanged.connect(self._on_kp_scale)
        root.addWidget(tweaks)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("sensorScroll")

        grid_host = QWidget()
        self.cards_grid = QGridLayout(grid_host)
        self.cards_grid.setSpacing(10)

        specs = (
            ("LT-001", "Drum Level", "mm", 0.0, 1000.0),
            ("PT-001", "Drum Pressure", "bar", 0.0, 250.0),
            ("TT-001", "Steam Temp", "°C", 0.0, 800.0),
            ("FT-001", "Feedwater Flow", "%", 0.0, 150.0),
            ("FT-002", "Steam Flow", "%", 0.0, 150.0),
        )
        self.cards: dict[str, SensorCard] = {}
        for idx, (tag, name, unit, lo, hi) in enumerate(specs):
            card = SensorCard(tag, name, unit, lo, hi)
            card.fault_changed.connect(self.sensor_fault_requested.emit)
            self.cards[tag] = card
            self.cards_grid.addWidget(card, idx // 2, idx % 2)

        scroll.setWidget(grid_host)
        root.addWidget(scroll, 1)

    def _preset_bias(self):
        self.reset_all()
        lt = self.cards["LT-001"]
        lt.bias_slider.setValue(80)  # +40.0 mm

    def _preset_dropout(self):
        self.reset_all()
        lt = self.cards["LT-001"]
        lt.mode_combo.setCurrentIndex(lt.mode_combo.findData(SensorFault.BAD_SIGNAL))

    def _preset_blowdown(self):
        self.reset_all()
        self.bd_slider.setValue(120)  # 12.0% blowdown

    def _on_blowdown(self, raw_val: int):
        pct = round(raw_val * 0.1, 1)
        self.bd_val.setText(f"{pct:.1f} %")
        self.bd_bar.set_values(pct, pct)
        self.blowdown_changed.emit(pct)
        self._refresh_diagram()

    def _on_kp_scale(self, raw_val: int):
        mult = round(raw_val / 100.0, 2)
        self.kp_val.setText(f"{mult:.2f}×")
        self.kp_bar.set_values(1.0, mult)
        self.kp_scale_changed.emit(mult)
        self._refresh_diagram()

    def reset_all(self):
        for card in self.cards.values():
            card.reset_controls()
        self.bd_slider.setValue(0)
        self.kp_slider.setValue(100)
        self._refresh_diagram()

    def sync_suite(self, suite: BoilerSensorSuite):
        for tag, tx in suite.by_tag().items():
            if tag in self.cards:
                self.cards[tag].sync_from_transmitter(tx.fault)

    def set_loop_context(self, setpoint_mm: float, valve_pct: float):
        self._setpoint = setpoint_mm
        self._valve_pct = valve_pct
        self._refresh_diagram()

    def _refresh_diagram(self):
        snap = self._latest_snapshot
        true_lvl = snap.level.true_value if snap else 500.0
        meas_lvl = snap.level.measured_value if snap else 500.0
        lt_fault = snap.level.fault if snap else SensorFault.NORMAL
        self.loop_diagram.update_state(
            true_level=true_lvl,
            meas_level=meas_lvl,
            setpoint=self._setpoint,
            valve_pct=self._valve_pct,
            blowdown_pct=round(self.bd_slider.value() * 0.1, 1),
            kp_mult=round(self.kp_slider.value() / 100.0, 2),
            lt_fault=lt_fault,
        )

    def refresh(self, snapshot: ProcessSensorSnapshot | None):
        self._latest_snapshot = snapshot
        if snapshot is None:
            self._refresh_diagram()
            return
        mapping = {
            "LT-001": snapshot.level,
            "PT-001": snapshot.pressure,
            "TT-001": snapshot.temperature,
            "FT-001": snapshot.feedwater_flow,
            "FT-002": snapshot.steam_flow,
        }
        faults = 0
        for tag, reading in mapping.items():
            if reading.fault is not SensorFault.NORMAL:
                faults += 1
            if tag in self.cards:
                self.cards[tag].update_reading(reading)
        self.summary_lbl.setText(f"{faults} ACTIVE FAULT{'S' if faults != 1 else ''}")
        self._refresh_diagram()


SENSOR_STYLESHEET = """
#sensorDashboard, #sensorScroll { background: #11151a; }
#tweakPanel, #sensorCard {
    background: #181e26;
    border: 1px solid #293444;
    border-radius: 8px;
}
#presetButton {
    color: #cbd5e1;
    background: #1b232e;
    border: 1px solid #314155;
    border-radius: 5px;
    font-family: Consolas;
    font-size: 10px;
    font-weight: 700;
    padding: 4px 8px;
}
#presetButton:hover {
    color: #38bdf8;
    border-color: #38bdf8;
}
#sensorTitle { color: #f1f5f9; font-family: Consolas; font-size: 12px; font-weight: 700; }
#sensorMono { color: #94a3b8; font-family: Consolas; font-size: 11px; }
#sensorMonoBright { color: #fbbf24; font-family: Consolas; font-size: 12px; font-weight: 700; }
#sensorHint { color: #7c8da3; font-size: 10px; }
#sensorMiniCaption { color: #38bdf8; font-size: 10px; font-weight: 700; }
#sensorMiniVal { color: #e2e8f0; font-family: Consolas; font-size: 11px; min-width: 46px; }
#sensorSummary {
    color: #34d399;
    background: #132821;
    border: 1px solid #1f5140;
    border-radius: 5px;
    font-family: Consolas;
    font-size: 10px;
    font-weight: 700;
    padding: 4px 9px;
}
#sensorOkBadge {
    color: #34d399;
    background: #132821;
    border: 1px solid #1f5140;
    border-radius: 4px;
    font-family: Consolas;
    font-size: 10px;
    font-weight: 700;
    padding: 2px 8px;
}
#sensorFaultBadge {
    color: #fbbf24;
    background: #2e2010;
    border: 1px solid #925814;
    border-radius: 4px;
    font-family: Consolas;
    font-size: 10px;
    font-weight: 700;
    padding: 2px 8px;
}
"""