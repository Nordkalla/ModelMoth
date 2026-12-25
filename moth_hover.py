
"""Responsive botanical widget interactions."""

from PySide6.QtCore import QObject, QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView,
    QPushButton, QToolButton, QComboBox, QTabBar
)

BUTTON_STYLE = """
QPushButton[mothHover="true"]:enabled,
QToolButton[mothHover="true"]:enabled {
    background-color: #c9ddbf;
}
QPushButton#primary[mothHover="true"]:enabled {
    background-color: #3d6038;
    color: white;
}
QComboBox[mothHover="true"]:enabled {
    background-color: #f0f5e9;
    border-color: #8ba681;
}
"""

VIEW_STYLE = """
QAbstractItemView::item:hover:!selected {
    background-color: #dce9d5;
    color: #30492f;
}
QAbstractItemView::item:selected {
    background-color: #c4d9bb;
    color: #294a32;
}
QAbstractItemView::item:selected:hover {
    background-color: #b4cfa8;
}
"""

class HoverController(QObject):
    def prepare(self, widget):
        if widget.property("mothHoverPrepared"):
            return

        widget.setProperty("mothHoverPrepared", True)

        if isinstance(widget, QAbstractItemView):
            widget.setMouseTracking(True)
            widget.viewport().setMouseTracking(True)
            widget.viewport().setAttribute(
                Qt.WidgetAttribute.WA_Hover, True
            )
            widget.setStyleSheet(
                widget.styleSheet() + VIEW_STYLE
            )

        elif isinstance(widget, (
            QPushButton, QToolButton, QComboBox
        )):
            widget.setAttribute(
                Qt.WidgetAttribute.WA_Hover, True
            )
            widget.setMouseTracking(True)
            widget.setStyleSheet(
                widget.styleSheet() + BUTTON_STYLE
            )

        elif isinstance(widget, QTabBar):
            widget.setMouseTracking(True)
            widget.setAttribute(
                Qt.WidgetAttribute.WA_Hover, True
            )

    def eventFilter(self, obj, event):
        kind = event.type()

        supported = isinstance(obj, (
            QPushButton, QToolButton, QComboBox,
            QAbstractItemView, QTabBar
        ))

        if supported:
            if kind == QEvent.Type.Show:
                self.prepare(obj)

            elif kind in (
                QEvent.Type.Enter,
                QEvent.Type.Leave,
                QEvent.Type.Hide
            ):
                if isinstance(obj, (
                    QPushButton, QToolButton, QComboBox
                )):
                    self.prepare(obj)

                    active = kind == QEvent.Type.Enter

                    if obj.property("mothHover") != active:
                        obj.setProperty("mothHover", active)
                        obj.style().unpolish(obj)
                        obj.style().polish(obj)
                        obj.update()

        if kind in (
            QEvent.Type.MouseMove,
            QEvent.Type.HoverMove,
            QEvent.Type.Leave
        ):
            parent = obj.parent()

            if isinstance(parent, QAbstractItemView):
                if obj is parent.viewport():
                    obj.update()

        return False

def install(app):
    controller = HoverController(app)
    app._responsive_hover = controller
    app.installEventFilter(controller)

    def prepare_existing():
        for widget in QApplication.allWidgets():
            if isinstance(widget, (
                QPushButton, QToolButton, QComboBox,
                QAbstractItemView, QTabBar
            )):
                controller.prepare(widget)

    QTimer.singleShot(0, prepare_existing)
