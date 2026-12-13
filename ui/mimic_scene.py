"""Realistic industrial P&ID mimic for the boiler drum overview."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)

from models.alarm import AlarmPriority

SCENE_WIDTH = 1460
SCENE_HEIGHT = 760

LEVEL_MIN_MM = 200.0
LEVEL_MAX_MM = 850.0
LL_LIMIT_MM = 350.0
HH_LIMIT_MM = 650.0

BG_CANVAS = QColor("#11161d")
PIPE_WATER = QColor("#29b8cc")
PIPE_STEAM = QColor("#db798b")
STEEL_DARK = QColor("#242c37")
STEEL_MID = QColor("#3a4656")
STEEL_LIGHT = QColor("#8ea0b5")
FLANGE_COL = QColor("#b0c0d4")
TEXT_PRIMARY = QColor("#f1f5f9")
TEXT_MUTED = QColor("#94a3b8")
TEXT_ACCENT = QColor("#7dd3fc")
SETPOINT_COLOR = QColor("#f5c451")

ALARM_STYLES = {
    None: (QColor("#394657"), QColor("#171e28"), QColor("#f1f5f9")),
    AlarmPriority.WARNING: (QColor("#e5a93c"), QColor("#2f2514"), QColor("#fde68a")),
    AlarmPriority.CRITICAL: (QColor("#e55967"), QColor("#36191e"), QColor("#fecdd3")),
}


class DrumVesselItem(QGraphicsItem):
    """Horizontal cylindrical boiler drum with dished ends, saddles, level sight, and limits."""

    def __init__(self, x: float, y: float, width: float = 310.0, height: float = 176.0):
        super().__init__()
        self.setPos(x, y)
        self._w = width
        self._h = height
        self._level_mm = 500.0
        self._setpoint_mm = 500.0
        self._alarm_priority: AlarmPriority | None = None

    def boundingRect(self) -> QRectF:
        return QRectF(-82, -42, self._w + 164, self._h + 88)

    def set_level(self, level_mm: float):
        level_mm = float(level_mm)
        if level_mm != self._level_mm:
            self.prepareGeometryChange()
            self._level_mm = level_mm
            self.update()

    def set_setpoint(self, setpoint_mm: float):
        setpoint_mm = float(setpoint_mm)
        if setpoint_mm != self._setpoint_mm:
            self.prepareGeometryChange()
            self._setpoint_mm = setpoint_mm
            self.update()

    def set_alarm_priority(self, priority: AlarmPriority | None):
        if priority != self._alarm_priority:
            self._alarm_priority = priority
            self.update()

    def _y_for_level(self, mm: float, inner: QRectF) -> float:
        clamped = max(LEVEL_MIN_MM, min(LEVEL_MAX_MM, mm))
        frac = (clamped - LEVEL_MIN_MM) / (LEVEL_MAX_MM - LEVEL_MIN_MM)
        return inner.bottom() - frac * inner.height()

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(painter.RenderHint.Antialiasing)

        # Concrete/steel support plinth & saddles underneath drum
        plinth = QRectF(28, self._h + 2, self._w - 56, 8)
        painter.setPen(QPen(STEEL_MID, 1.0))
        painter.setBrush(QBrush(STEEL_DARK))
        painter.drawRoundedRect(plinth, 2, 2)

        for sx in (56.0, self._w - 86.0):
            saddle = QPolygonF([
                QPointF(sx + 6, self._h - 14),
                QPointF(sx + 24, self._h - 14),
                QPointF(sx + 30, self._h + 3),
                QPointF(sx, self._h + 3),
            ])
            painter.setPen(QPen(STEEL_LIGHT, 1.2))
            painter.setBrush(QBrush(QColor("#2a3441")))
            painter.drawPolygon(saddle)

        # Cylindrical vessel body with dished end caps
        cap_r = self._h * 0.42
        shell = QRectF(0, 0, self._w, self._h)
        inner = shell.adjusted(10, 8, -10, -8)

        vessel_path = QPainterPath()
        vessel_path.addRoundedRect(shell, cap_r, cap_r)

        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner, cap_r * 0.85, cap_r * 0.85)

        # Steam space gradient
        steam_grad = QLinearGradient(0, inner.top(), 0, inner.bottom())
        steam_grad.setColorAt(0.0, QColor(36, 46, 59, 235))
        steam_grad.setColorAt(1.0, QColor(22, 29, 38, 245))

        painter.save()
        painter.setClipPath(inner_path)
        painter.fillRect(inner, QBrush(steam_grad))

        # Liquid fill column
        liq_top = self._y_for_level(self._level_mm, inner)
        liq_rect = QRectF(inner.left(), liq_top, inner.width(), max(0.0, inner.bottom() - liq_top))
        if liq_rect.height() > 0:
            liq_grad = QLinearGradient(0, liq_rect.top(), 0, liq_rect.bottom())
            liq_grad.setColorAt(0.0, QColor(41, 184, 204, 190))
            liq_grad.setColorAt(0.55, QColor(24, 134, 158, 215))
            liq_grad.setColorAt(1.0, QColor(14, 88, 112, 235))
            painter.fillRect(liq_rect, QBrush(liq_grad))

            # Bright water surface line
            painter.setPen(QPen(QColor("#bae6fd"), 1.6))
            painter.drawLine(QPointF(inner.left(), liq_top), QPointF(inner.right(), liq_top))

        # Cylindrical specular highlight across top third
        cyl_shine = QLinearGradient(0, shell.top(), 0, shell.bottom())
        cyl_shine.setColorAt(0.0, QColor(255, 255, 255, 24))
        cyl_shine.setColorAt(0.22, QColor(255, 255, 255, 4))
        cyl_shine.setColorAt(0.75, QColor(0, 0, 0, 10))
        cyl_shine.setColorAt(1.0, QColor(0, 0, 0, 55))
        painter.fillRect(shell, QBrush(cyl_shine))

        # End-cap seam lines
        seam_pen = QPen(QColor(148, 163, 184, 55), 1.0)
        painter.setPen(seam_pen)
        painter.drawArc(QRectF(6, 8, 42, self._h - 16), 90 * 16, 180 * 16)
        painter.drawArc(QRectF(self._w - 48, 8, 42, self._h - 16), -90 * 16, 180 * 16)
        painter.restore()

        # LL and HH alarm threshold lines
        for mm, label, col in (
            (HH_LIMIT_MM, f"HH {int(HH_LIMIT_MM)}", QColor("#f87171")),
            (LL_LIMIT_MM, f"LL {int(LL_LIMIT_MM)}", QColor("#fbbf24")),
        ):
            ty = self._y_for_level(mm, inner)
            painter.setPen(QPen(col, 1.1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(inner.left() + 14, ty), QPointF(inner.right() - 14, ty))
            painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            painter.setPen(col)
            painter.drawText(
                QRectF(-78, ty - 8, 70, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                label,
            )

        # Active setpoint line & badge below drum
        sp_y = self._y_for_level(self._setpoint_mm, inner)
        painter.setPen(QPen(SETPOINT_COLOR, 1.8))
        painter.drawLine(QPointF(inner.left() + 10, sp_y), QPointF(inner.right() - 10, sp_y))

        painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        painter.setPen(SETPOINT_COLOR)
        painter.drawText(
            QRectF(0, self._h + 13, self._w, 18),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            f"SP  {self._setpoint_mm:.1f} mm",
        )

        # Outer drum outline (alarm-aware)
        stroke_col, _, _ = ALARM_STYLES[self._alarm_priority]
        border_col = stroke_col if self._alarm_priority is not None else QColor("#8fa1b6")
        border_w = 2.6 if self._alarm_priority is not None else 2.0
        painter.setPen(QPen(border_col, border_w))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(vessel_path)

        # Vessel nameplate in steam dome
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.setPen(TEXT_PRIMARY)
        painter.drawText(
            QRectF(0, 14, self._w, 18),
            Qt.AlignmentFlag.AlignHCenter,
            "BOILER DRUM  ·  V-101",
        )


class TagCallout(QGraphicsRectItem):
    """Compact instrument readout badge with accent strip, tag ID, and live value."""

    def __init__(
        self,
        tag_code: str,
        title: str,
        unit: str,
        x: float,
        y: float,
        w: float = 172.0,
        h: float = 58.0,
        accent: QColor = TEXT_ACCENT,
    ):
        super().__init__(0, 0, w, h)
        self.setPos(x, y)
        self._w = w
        self._h = h
        self._unit = unit
        self._accent = accent
        self._alarm_priority: AlarmPriority | None = None

        self.setBrush(QBrush(QColor("#171e28")))
        self.setPen(QPen(QColor("#364252"), 1.2))

        self._accent_bar = QGraphicsRectItem(0, 0, 4, h, self)
        self._accent_bar.setBrush(QBrush(accent))
        self._accent_bar.setPen(QPen(Qt.PenStyle.NoPen))

        self._code_item = QGraphicsSimpleTextItem(f"{tag_code} · {title.upper()}", self)
        self._code_item.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
        self._code_item.setBrush(QBrush(accent))
        self._code_item.setPos(11, 7)

        self._val_item = QGraphicsSimpleTextItem(f"-- {unit}".strip(), self)
        self._val_item.setFont(QFont("Consolas", 13, QFont.Weight.Bold))
        self._val_item.setBrush(QBrush(TEXT_PRIMARY))
        self._val_item.setPos(11, 24)

    def set_value(self, value_str: str):
        suffix = f" {self._unit}" if self._unit else ""
        self._val_item.setText(f"{value_str}{suffix}")

    def set_alarm_priority(self, priority: AlarmPriority | None):
        if priority == self._alarm_priority:
            return
        self._alarm_priority = priority
        border_col, fill_col, val_col = ALARM_STYLES[priority]
        self.setBrush(QBrush(fill_col))
        self.setPen(QPen(border_col, 2.0 if priority is not None else 1.2))
        self._accent_bar.setBrush(QBrush(border_col if priority is not None else self._accent))
        self._val_item.setBrush(QBrush(val_col))


def _add_flange(scene, x: float, y: float, horizontal: bool, color: QColor):
    if horizontal:
        rect = QGraphicsRectItem(x - 2, y - 7, 4, 14)
    else:
        rect = QGraphicsRectItem(x - 7, y - 2, 14, 4)
    rect.setBrush(QBrush(color))
    rect.setPen(QPen(QColor("#0f141b"), 1.0))
    scene.addItem(rect)


def _add_pipe(scene, points: list[tuple[float, float]], color: QColor, width: float = 5.0):
    path = QPainterPath()
    path.moveTo(points[0][0], points[0][1])
    for px, py in points[1:]:
        path.lineTo(px, py)

    # Dark outer casing for depth
    casing = QGraphicsPathItem(path)
    casing.setPen(
        QPen(
            QColor("#0c1016"),
            width + 3.0,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    scene.addItem(casing)

    # Colored process core
    core = QGraphicsPathItem(path)
    core.setPen(
        QPen(
            color,
            width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    scene.addItem(core)


def _add_arrow(scene, x: float, y: float, angle_deg: float, color: QColor, size: float = 7.0):
    poly = QPolygonF([
        QPointF(size, 0),
        QPointF(-size * 0.75, -size * 0.65),
        QPointF(-size * 0.35, 0),
        QPointF(-size * 0.75, size * 0.65),
    ])
    item = QGraphicsPolygonItem(poly)
    item.setPos(x, y)
    item.setRotation(angle_deg)
    item.setBrush(QBrush(color))
    item.setPen(QPen(Qt.PenStyle.NoPen))
    scene.addItem(item)


def _add_label(scene, text: str, x: float, y: float, centered_on_x: float | None = None, color: QColor = TEXT_MUTED):
    label = QGraphicsSimpleTextItem(text)
    label.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
    label.setBrush(QBrush(color))
    if centered_on_x is not None:
        x = centered_on_x - label.boundingRect().width() / 2.0
    label.setPos(x, y)
    scene.addItem(label)
    return label


def _draw_turbine_unit(scene, cx: float, cy: float):
    # Skid baseplate
    skid = QGraphicsRectItem(cx - 72, cy + 34, 184, 7)
    skid.setBrush(QBrush(STEEL_DARK))
    skid.setPen(QPen(STEEL_MID, 1.0))
    scene.addItem(skid)

    # Bearing pedestals
    for bx in (cx - 60, cx + 44, cx + 92):
        ped = QGraphicsRectItem(bx - 6, cy + 6, 12, 28)
        ped.setBrush(QBrush(STEEL_MID))
        ped.setPen(QPen(STEEL_LIGHT, 1.0))
        scene.addItem(ped)

    # Tapered multi-stage steam turbine shell with gradient
    casing = QPolygonF([
        QPointF(cx - 50, cy - 16),
        QPointF(cx + 42, cy - 28),
        QPointF(cx + 42, cy + 28),
        QPointF(cx - 50, cy + 16),
    ])
    turb_grad = QLinearGradient(0, cy - 28, 0, cy + 28)
    turb_grad.setColorAt(0.0, QColor("#49586b"))
    turb_grad.setColorAt(0.5, QColor("#2c3643"))
    turb_grad.setColorAt(1.0, QColor("#1b222c"))

    item = QGraphicsPolygonItem(casing)
    item.setBrush(QBrush(turb_grad))
    item.setPen(QPen(FLANGE_COL, 1.8))
    scene.addItem(item)

    # Stage ribs & flange
    for dx in (-24, -4, 16):
        rib = QGraphicsLineItem(cx + dx, cy - 15 - max(0, dx + 24) * 0.2, cx + dx, cy + 15 + max(0, dx + 24) * 0.2)
        rib.setPen(QPen(QColor("#78889c"), 1.3))
        scene.addItem(rib)

    # Rotor shaft + generator housing
    shaft = QGraphicsLineItem(cx - 64, cy + 6, cx + 86, cy + 6)
    shaft.setPen(QPen(QColor("#cbd5e1"), 2.2))
    scene.addItem(shaft)

    gen = QGraphicsRectItem(cx + 80, cy - 10, 32, 32)
    gen.setBrush(QBrush(QColor("#252f3b")))
    gen.setPen(QPen(STEEL_LIGHT, 1.5))
    scene.addItem(gen)

    _add_label(scene, "STEAM TURBINE · T-101", 0, cy + 46, centered_on_x=cx + 12)


def _draw_condenser_unit(scene, x: float, y: float, w: float = 208.0, h: float = 88.0):
    # Support legs
    for lx in (x + 24, x + w - 36):
        leg = QGraphicsRectItem(lx, y + h + 8, 12, 12)
        leg.setBrush(QBrush(STEEL_DARK))
        leg.setPen(QPen(STEEL_MID, 1.0))
        scene.addItem(leg)

    # Shell + end flanges
    shell = QGraphicsRectItem(x, y, w, h)
    cond_grad = QLinearGradient(0, y, 0, y + h)
    cond_grad.setColorAt(0.0, QColor("#364252"))
    cond_grad.setColorAt(0.5, QColor("#212934"))
    cond_grad.setColorAt(1.0, QColor("#151b23"))
    shell.setBrush(QBrush(cond_grad))
    shell.setPen(QPen(FLANGE_COL, 1.8))
    scene.addItem(shell)

    for fx in (x - 4, x + w):
        flange = QGraphicsRectItem(fx, y - 4, 4, h + 8)
        flange.setBrush(QBrush(FLANGE_COL))
        flange.setPen(QPen(QColor("#0f141b"), 1.0))
        scene.addItem(flange)

    # Tube bundle & condensate pool at bottom
    for ty in (y + 18, y + 32, y + 46):
        tube = QGraphicsLineItem(x + 14, ty, x + w - 14, ty)
        tube.setPen(QPen(QColor("#64748b"), 1.2))
        scene.addItem(tube)

    hotwell = QGraphicsRectItem(x + 12, y + h - 22, w - 24, 16)
    hotwell.setBrush(QBrush(QColor(41, 184, 204, 115)))
    hotwell.setPen(QPen(PIPE_WATER, 1.0))
    scene.addItem(hotwell)

    _add_label(scene, "SURFACE CONDENSER · C-101", 0, y + h + 24, centered_on_x=x + w / 2.0)


def _draw_pump_skid(scene, cx: float, cy: float):
    # Baseplate
    skid = QGraphicsRectItem(cx - 56, cy + 24, 112, 6)
    skid.setBrush(QBrush(STEEL_DARK))
    skid.setPen(QPen(STEEL_MID, 1.0))
    scene.addItem(skid)

    # Motor block on right
    motor = QGraphicsRectItem(cx + 18, cy - 8, 30, 32)
    motor.setBrush(QBrush(QColor("#26303d")))
    motor.setPen(QPen(STEEL_LIGHT, 1.4))
    scene.addItem(motor)

    # Volute pump casing on left
    r = 21.0
    vol_grad = QRadialGradient(cx - 12, cy + 4, r)
    vol_grad.setColorAt(0.0, QColor("#3a4859"))
    vol_grad.setColorAt(1.0, QColor("#1b222c"))
    casing = scene.addEllipse(cx - 12 - r, cy + 8 - r, r * 2, r * 2, QPen(FLANGE_COL, 1.8), QBrush(vol_grad))
    casing.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)

    # Impeller blades
    for angle in (0, 120, 240):
        blade = QPolygonF([
            QPointF(0, 0),
            QPointF(12, -5),
            QPointF(14, 3),
        ])
        item = QGraphicsPolygonItem(blade)
        item.setPos(cx - 12, cy + 8)
        item.setRotation(angle)
        item.setBrush(QBrush(PIPE_WATER))
        item.setPen(QPen(Qt.PenStyle.NoPen))
        scene.addItem(item)

    _add_label(scene, "FEEDWATER PUMP · BFP-01", 0, cy + 34, centered_on_x=cx)


def _draw_control_valve(scene, cx: float, cy: float):
    s = 17.0
    left_cone = QPolygonF([QPointF(cx - s, cy - s * 0.75), QPointF(cx, cy), QPointF(cx - s, cy + s * 0.75)])
    right_cone = QPolygonF([QPointF(cx + s, cy - s * 0.75), QPointF(cx, cy), QPointF(cx + s, cy + s * 0.75)])

    for poly in (left_cone, right_cone):
        item = QGraphicsPolygonItem(poly)
        item.setBrush(QBrush(QColor("#1a222c")))
        item.setPen(QPen(PIPE_WATER, 2.0))
        scene.addItem(item)

    _add_flange(scene, cx - s, cy, horizontal=False, color=FLANGE_COL)
    _add_flange(scene, cx + s, cy, horizontal=False, color=FLANGE_COL)

    stem = QGraphicsLineItem(cx, cy, cx, cy - s - 13)
    stem.setPen(QPen(QColor("#cbd5e1"), 1.8))
    scene.addItem(stem)

    actuator = scene.addEllipse(cx - 12, cy - s - 24, 24, 12, QPen(FLANGE_COL, 1.6), QBrush(QColor("#222b37")))
    actuator.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)

    _add_label(scene, "FCV-001", 0, cy + s + 8, centered_on_x=cx)


def build_layout(scene) -> dict[str, object]:
    """Build a realistic P&ID mimic for the boiler drum loop and return updatable items."""
    scene.clear()
    scene.setBackgroundBrush(QBrush(BG_CANVAS))

    # Header & bottom flow labels
    _add_label(scene, "MAIN STEAM HEADER", 220, 62, color=PIPE_STEAM)
    _add_label(scene, "CONDENSATE & FEEDWATER RETURN", 220, 656, color=PIPE_WATER)

    # Steam header: Drum nozzle (365, 225) -> up to header (y=96) -> across to turbine inlet (810, 224)
    _add_pipe(scene, [(365, 225), (365, 96), (810, 96), (810, 224)], PIPE_STEAM, width=5.0)
    _add_flange(scene, 365, 219, horizontal=False, color=FLANGE_COL)
    _add_flange(scene, 810, 216, horizontal=False, color=FLANGE_COL)
    _add_arrow(scene, 595, 96, 0, PIPE_STEAM)
    _add_arrow(scene, 810, 162, 90, PIPE_STEAM)

    # Turbine exhaust (852, 246) -> across -> down to condenser top nozzle (1144, 320)
    _add_pipe(scene, [(852, 246), (1144, 246), (1144, 320)], PIPE_STEAM, width=4.5)
    _add_flange(scene, 1144, 316, horizontal=False, color=FLANGE_COL)
    _add_arrow(scene, 1005, 246, 0, PIPE_STEAM)
    _add_arrow(scene, 1144, 286, 90, PIPE_STEAM)

    # Condensate & feedwater return: Condenser bottom (1144, 408) -> down to y=620 -> left to drum (365, 401)
    _add_pipe(scene, [(1144, 408), (1144, 620), (365, 620), (365, 401)], PIPE_WATER, width=5.0)
    _add_flange(scene, 1144, 412, horizontal=False, color=FLANGE_COL)
    _add_flange(scene, 365, 407, horizontal=False, color=FLANGE_COL)
    _add_arrow(scene, 995, 620, 180, PIPE_WATER)
    _add_arrow(scene, 690, 620, 180, PIPE_WATER)
    _add_arrow(scene, 365, 510, -90, PIPE_WATER)

    # Equipment
    drum_item = DrumVesselItem(220, 225, width=310, height=176)
    scene.addItem(drum_item)

    _draw_turbine_unit(scene, 815, 240)
    _draw_condenser_unit(scene, 1040, 320, w=208, h=88)
    _draw_pump_skid(scene, 845, 620)
    _draw_control_valve(scene, 535, 620)

    # Well-spaced instrument callouts
    tags: dict[str, object] = {
        "drum_visual": drum_item,
        "temperature": TagCallout("01TT001", "Steam Temp", "°C", 405, 116, w=172, h=58, accent=PIPE_STEAM),
        "steam_flow": TagCallout("01FT002", "Steam Flow", "%", 885, 116, w=172, h=58, accent=PIPE_STEAM),
        "steam_demand": TagCallout("01LD001", "Load Demand", "%", 1074, 116, w=172, h=58, accent=PIPE_STEAM),
        "level": TagCallout("01LT001", "Drum Level", "mm", 558, 232, w=172, h=58, accent=PIPE_WATER),
        "pressure": TagCallout("01PT001", "Drum Pressure", "bar", 558, 304, w=172, h=58, accent=TEXT_ACCENT),
        "valve": TagCallout("01FCV001", "Valve Cmd", "%", 448, 496, w=172, h=58, accent=PIPE_WATER),
        "feedwater": TagCallout("01FT001", "Feedwater", "%", 758, 496, w=172, h=58, accent=PIPE_WATER),
    }

    for item in tags.values():
        if isinstance(item, TagCallout):
            scene.addItem(item)

    return tags