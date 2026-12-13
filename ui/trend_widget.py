"""Real-time operator trends for the boiler-drum control loop."""

import pyqtgraph as pg

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from models.alarm import AlarmPriority, DRUM_LEVEL_ALARMS


COLOR_BACKGROUND = "#f3f6f8"
COLOR_PLOT = "#ffffff"
COLOR_GRID = "#d5dfe5"
COLOR_TEXT = "#536a7b"
COLOR_LEVEL = "#167e8b"
COLOR_SETPOINT = "#a96b12"
COLOR_FEEDWATER = "#34794b"
COLOR_STEAM = "#b74e58"
COLOR_DEMAND = "#788b99"
COLOR_VALVE = "#5275b2"


class TrendDashboard(QWidget):
    """Three coordinated trend plots sharing a trailing time window."""

    clear_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("trendDashboard")
        self.history = None
        self.window_seconds = 60
        self._curves = {}
        self._plots = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)
        root.addLayout(self._build_header())

        self.level_plot = self._build_plot(
            title="DRUM LEVEL CONTROL",
            units="mm",
            minimum=250,
            maximum=750,
        )
        warning_limits = sorted(
            definition.limit
            for definition in DRUM_LEVEL_ALARMS
            if definition.priority is AlarmPriority.WARNING
        )
        normal_band = pg.LinearRegionItem(
            values=warning_limits,
            orientation="horizontal",
            brush=pg.mkBrush(76, 145, 94, 22),
            movable=False,
        )
        normal_band.setZValue(-10)
        self.level_plot.addItem(normal_band)
        for definition in DRUM_LEVEL_ALARMS:
            color = (
                "#bd5961"
                if definition.priority is AlarmPriority.CRITICAL
                else "#b77e21"
            )
            limit_line = pg.InfiniteLine(
                pos=definition.limit,
                angle=0,
                pen=pg.mkPen(
                    color,
                    width=1,
                    style=Qt.PenStyle.DashLine,
                ),
                movable=False,
                label=f"{definition.message.removeprefix('DRUM LEVEL ')} {definition.limit:.0f} mm",
                labelOpts={"position": 0.98, "anchors": [(1, 1), (1, 0)], "color": COLOR_TEXT, "fill": COLOR_PLOT},
            )
            self.level_plot.addItem(limit_line)
        self._add_curve(self.level_plot, "level", "LEVEL PV", COLOR_LEVEL, width=2.5)
        self._add_curve(
            self.level_plot,
            "setpoint",
            "LEVEL SP",
            COLOR_SETPOINT,
            dashed=True,
        )

        self.flow_plot = self._build_plot(
            title="PROCESS FLOW BALANCE",
            units="%",
            minimum=0,
            maximum=125,
        )
        self._add_curve(self.flow_plot, "feedwater", "FEEDWATER", COLOR_FEEDWATER, width=2.5)
        self._add_curve(self.flow_plot, "steam_flow", "STEAM FLOW", COLOR_STEAM, width=2.5)
        self._add_curve(
            self.flow_plot,
            "steam_demand",
            "STEAM DEMAND",
            COLOR_DEMAND,
            dashed=True,
        )

        self.valve_plot = self._build_plot(
            title="FEEDWATER VALVE OUTPUT",
            units="%",
            minimum=0,
            maximum=105,
        )
        maximum_line = pg.InfiniteLine(
            pos=100,
            angle=0,
            pen=pg.mkPen("#b77e21", width=1, style=Qt.PenStyle.DashLine),
            movable=False,
        )
        self.valve_plot.addItem(maximum_line)
        self._add_curve(self.valve_plot, "valve", "FCV-001 POSITION", COLOR_VALVE, width=2.5)

        self.flow_plot.setXLink(self.level_plot)
        self.valve_plot.setXLink(self.level_plot)

        for plot in self._plots:
            root.addWidget(plot, 1)

        self.valve_plot.setLabel(
            "bottom",
            "TIME BEFORE PRESENT",
            units="s",
            color=COLOR_TEXT,
            size="9pt",
        )

        footer = QLabel("Historical samples continue recording while the Overview screen is open.")
        footer.setObjectName("trendHint")
        root.addWidget(footer)

    def _build_header(self):
        row = QHBoxLayout()
        title = QLabel("CONTROL LOOP TRENDS")
        title.setObjectName("sectionTitle")
        row.addWidget(title)
        row.addStretch()

        caption = QLabel("WINDOW")
        caption.setObjectName("trendCaption")
        row.addWidget(caption)

        self.window_selector = QComboBox()
        self.window_selector.setObjectName("trendWindow")
        for seconds in (30, 60, 120, 300):
            self.window_selector.addItem(f"{seconds} s", seconds)
        self.window_selector.setCurrentIndex(1)
        self.window_selector.currentIndexChanged.connect(self._change_window)
        row.addWidget(self.window_selector)

        clear_button = QPushButton("CLEAR")
        clear_button.setObjectName("trendClear")
        clear_button.clicked.connect(self._request_clear)
        row.addWidget(clear_button)
        return row

    def _build_plot(self, title, units, minimum, maximum):
        plot = pg.PlotWidget(background=COLOR_PLOT)
        plot.setObjectName("trendPlot")
        plot.setTitle(title, color=COLOR_TEXT, size="10pt", bold=True)
        plot.setLabel("left", units=units, color=COLOR_TEXT, size="9pt")
        plot.showGrid(x=True, y=True, alpha=0.12)
        plot.setMouseEnabled(x=False, y=False)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setYRange(minimum, maximum, padding=0)
        plot.setXRange(-self.window_seconds, 0, padding=0)
        plot.getPlotItem().setContentsMargins(8, 4, 8, 4)

        for axis_name in ("left", "bottom"):
            axis = plot.getAxis(axis_name)
            axis.setPen(pg.mkPen(COLOR_GRID))
            axis.setTextPen(pg.mkPen(COLOR_TEXT))
            axis.setStyle(tickFont=self.font())

        legend = plot.addLegend(offset=(10, 8))
        legend.setBrush(pg.mkBrush(255, 255, 255, 238))
        legend.setPen(pg.mkPen("#dbe3e9"))
        self._plots.append(plot)
        return plot

    def _add_curve(self, plot, key, label, color, width=2.0, dashed=False):
        style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        self._curves[key] = plot.plot(
            [],
            [],
            name=label,
            pen=pg.mkPen(color, width=width, style=style),
            connect="finite",
        )

    def _change_window(self):
        self.window_seconds = int(self.window_selector.currentData())
        if self.history is not None:
            self.refresh(self.history)

    def _request_clear(self):
        self.clear_requested.emit()

    def refresh(self, history):
        self.history = history
        values = history.series(self.window_seconds)
        for name, curve in self._curves.items():
            curve.setData(values["time"], values[name])
        self.level_plot.setXRange(-self.window_seconds, 0, padding=0)


TREND_STYLESHEET = """
#trendDashboard { background: #f3f6f8; }
#trendPlot { border: 1px solid #dbe3e9; border-radius: 7px; }
#trendCaption { color: #647789; font-size: 10px; font-weight: 700; }
#trendWindow { color: #183247; background: #ffffff; border: 1px solid #cbd7df; border-radius: 5px; padding: 5px 9px; }
#trendWindow QAbstractItemView { color: #183247; background: #ffffff; selection-background-color: #e7f3f4; }
#trendClear { color: #385265; background: #ffffff; border: 1px solid #cbd7df; border-radius: 5px; padding: 6px 11px; font-weight: 700; }
#trendClear:hover { color: #126d78; border-color: #7ab9c0; background: #f4fafb; }
#trendHint { color: #718393; font-size: 10px; }
"""
