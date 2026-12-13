"""CSV episode analysis with standard step-response metrics."""

import csv
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QVBoxLayout, QWidget,
)


def load_episode(path, episode_id):
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("episode_id") == episode_id]
    rows.sort(key=lambda r: float(r["time_s"]))
    return rows


def step_metrics(rows, band_pct=2.0):
    """Metrics relative to the first setpoint transition, using linear crossing interpolation."""
    if len(rows) < 3:
        raise ValueError("Episode has too few samples")
    times = [float(r["time_s"]) for r in rows]
    pv = [float(r["drum_level_mm"]) for r in rows]
    sp = [float(r["setpoint_mm"]) for r in rows]
    start = next((i for i in range(1, len(sp)) if sp[i] != sp[i-1]), None)
    if start is None:
        raise ValueError("No setpoint step found in this episode")
    initial, final = sum(pv[:start])/start, sp[start]
    delta = final - initial
    if abs(delta) < 1e-9:
        raise ValueError("Setpoint step has zero magnitude")
    response = [((x-initial)/delta) for x in pv[start:]]
    t = [x-times[start] for x in times[start:]]

    def crossing(target):
        for j in range(1, len(t)):
            if response[j-1] < target <= response[j]:
                frac=(target-response[j-1])/(response[j]-response[j-1])
                return t[j-1]+frac*(t[j]-t[j-1])
        return None

    peak_idx = max(range(len(response)), key=response.__getitem__)
    peak = response[peak_idx]
    tol=band_pct/100
    settle=next((t[i] for i in range(len(t)) if all(abs(x-1)<=tol for x in response[i:])), None)
    return {"Delay time (s)": crossing(.5), "Rise time 10–90% (s)": (
        (crossing(.9)-crossing(.1)) if crossing(.1) is not None and crossing(.9) is not None else None
    ), "Peak time (s)": t[peak_idx] if peak>1 else None,
    "Maximum overshoot (%)": max(0,(peak-1)*100), "Settling time ±%g%% (s)"%band_pct: settle,
    "plot_t": times, "plot_pv": pv, "plot_sp": sp}


class AnalysisDashboard(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent); self.setObjectName("analysisDashboard"); self.path=None
        root=QVBoxLayout(self); root.setContentsMargins(16,16,16,14); root.setSpacing(12)
        row=QHBoxLayout(); title=QLabel("CSV STEP RESPONSE ANALYSIS"); title.setObjectName("sectionTitle")
        self.file_label=QLabel("Select a generated dataset CSV"); self.file_label.setObjectName("mutedLabel")
        self.open_button=QPushButton("OPEN CSV"); self.open_button.clicked.connect(self.choose_file)
        self.episode=QComboBox(); self.episode.currentTextChanged.connect(self.refresh)
        row.addWidget(title); row.addStretch(); row.addWidget(self.file_label); row.addWidget(self.open_button); row.addWidget(self.episode); root.addLayout(row)
        self.cards=[]; grid=QGridLayout(); grid.setSpacing(10)
        for i in range(5):
            card=QFrame(); card.setObjectName("analysisMetric"); lay=QVBoxLayout(card)
            name=QLabel("—"); name.setObjectName("mutedLabel"); value=QLabel("—"); value.setObjectName("metricValue")
            lay.addWidget(name); lay.addWidget(value); self.cards.append((name,value)); grid.addWidget(card,i//3,i%3)
        root.addLayout(grid)
        self.plot=pg.PlotWidget(); self.plot.setBackground("#ffffff"); self.plot.showGrid(x=True,y=True,alpha=.18)
        self.plot.setLabel("left","Drum level","mm"); self.plot.setLabel("bottom","Time","s"); self.plot.addLegend()
        self.pv_curve=self.plot.plot([],[],name="Measured level",pen=pg.mkPen("#167e8b",width=2))
        self.sp_curve=self.plot.plot([],[],name="Setpoint",pen=pg.mkPen("#a96b12",width=2,style=Qt.PenStyle.DashLine))
        root.addWidget(self.plot,1)
        self.hint=QLabel("Metrics use the first setpoint step; settling band is ±2% of the step amplitude."); self.hint.setObjectName("mutedLabel"); root.addWidget(self.hint)
        self.open_button.setObjectName("trendClear")
        self.episode.setObjectName("trendWindow")
        self.plot.getPlotItem().setLabel("left", "Drum level (mm)", color="#536a7b")
        self.plot.getPlotItem().setLabel("bottom", "Time (s)", color="#536a7b")
        default_csv = Path(__file__).resolve().parents[1] / "data" / "boiler_drum_dataset.csv"
        if default_csv.is_file():
            self._load_file(default_csv)

    def choose_file(self):
        path,_=QFileDialog.getOpenFileName(self,"Open simulation CSV",str(Path(__file__).resolve().parents[1]/"data"),"CSV files (*.csv)")
        if not path: return
        self._load_file(Path(path))

    def _load_file(self, path):
        self.path=Path(path); self.file_label.setText(self.path.name)
        with self.path.open(newline="",encoding="utf-8-sig") as f: ids=sorted({r["episode_id"] for r in csv.DictReader(f)})
        self.episode.blockSignals(True); self.episode.clear(); self.episode.addItems(ids); self.episode.blockSignals(False); self.refresh()

    def refresh(self):
        if not self.path or not self.episode.currentText(): return
        try:
            m=step_metrics(load_episode(self.path,self.episode.currentText()))
            for (label,value),(key,val) in zip(self.cards,[(k,v) for k,v in m.items() if k not in ("plot_t","plot_pv","plot_sp")]):
                label.setText(key); value.setText("N/A" if val is None else f"{val:.2f}")
            self.pv_curve.setData(m["plot_t"],m["plot_pv"]); self.sp_curve.setData(m["plot_t"],m["plot_sp"]); self.hint.setText("Metrics use the first setpoint step; settling band is ±2% of step amplitude.")
        except (ValueError, KeyError, OSError) as e: self.hint.setText(str(e))
