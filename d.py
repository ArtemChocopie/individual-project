import os
import sys
import tempfile
import pythoncom
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPainter, QPixmap, QColor
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QLabel

from core import init_kompas, open_or_find_cdw


def render_cdw_to_pixmap(cdw_path=None, dpi=500):
    """Рендерит открытый или указанный чертёж .cdw в QPixmap высокого разрешения средствами КОМПАС-3D."""
    pythoncom.CoInitialize()
    tmp_path = None
    try:
        _, k7, const, _, k5, app = init_kompas()
        doc2d = open_or_find_cdw(app, cdw_path)
        if not doc2d:
            raise RuntimeError("Откройте чертёж .cdw в КОМПАС-3D перед запуском.")

        doc_name = str(doc2d.Name)
        d5 = k5.ActiveDocument2D()

        fd, tmp_path = tempfile.mkstemp(suffix=".png")
        os.close(fd)

        r_param = d5.RasterFormatParam()
        r_param.Init()
        r_param.format = 4           # 4 = PNG
        r_param.colorBPP = 24        # 24-битный цвет
        r_param.colorType = 3        # 3 = цветной (как на экране)
        r_param.extResolution = dpi  # разрешение DPI
        r_param.extScale = 1.0
        r_param.onlyThinLine = False
        r_param.multiPageOutput = False

        ok = d5.SaveAsToRasterFormat(tmp_path, r_param)
        if not ok or not os.path.exists(tmp_path) or os.path.getsize(tmp_path) == 0:
            raise RuntimeError("КОМПАС-3D не смог экспортировать лист чертежа в PNG.")

        pix = QPixmap(tmp_path)
        return doc_name, pix
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        pythoncom.CoUninitialize()


class SheetPreviewWidget(QWidget):
    def __init__(self, pixmap=None, parent=None):
        super().__init__(parent)
        self.pixmap = pixmap
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag_start = None
        self._cached_size = None
        self._cached_pix = None
        self.setMinimumSize(640, 480)
        self.setMouseTracking(True)

    def set_pixmap(self, pixmap):
        self.pixmap = pixmap
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._cached_size = None
        self._cached_pix = None
        self.update()

    def _fit_scale(self):
        if not self.pixmap or self.pixmap.isNull():
            return 1.0
        margin = 20.0
        avail_w = max(self.width() - margin * 2, 50.0)
        avail_h = max(self.height() - margin * 2, 50.0)
        return min(avail_w / self.pixmap.width(), avail_h / self.pixmap.height())

    def wheelEvent(self, event):
        if not self.pixmap or self.pixmap.isNull():
            return
        old_zoom = self.zoom
        factor = 1.18 if event.angleDelta().y() > 0 else 1 / 1.18
        new_zoom = max(0.75, min(10.0, old_zoom * factor))
        if abs(new_zoom - old_zoom) < 1e-6:
            return

        cursor_pos = event.position()
        center = QPointF(self.width() * 0.5, self.height() * 0.5)
        rel = cursor_pos - center - self.pan
        self.pan -= rel * (new_zoom / old_zoom - 1.0)
        self.zoom = new_zoom
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag_start is not None:
            self.pan += event.position() - self._drag_start
            self._drag_start = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_start = None
            self.setCursor(Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor(238, 241, 246))

        if not self.pixmap or self.pixmap.isNull():
            painter.setPen(QColor(120, 130, 145))
            painter.drawText(self.rect(), Qt.AlignCenter, "Нет изображения чертежа")
            return

        pw, ph = self.pixmap.width(), self.pixmap.height()
        scale = self._fit_scale() * self.zoom
        draw_w = max(1, int(round(pw * scale)))
        draw_h = max(1, int(round(ph * scale)))

        x = int(round((self.width() - draw_w) * 0.5 + self.pan.x()))
        y = int(round((self.height() - draw_h) * 0.5 + self.pan.y()))

        painter.fillRect(x + 4, y + 4, draw_w, draw_h, QColor(200, 206, 216))

        if scale < 0.9:
            target_size = (draw_w, draw_h)
            if self._cached_size != target_size or self._cached_pix is None:
                self._cached_pix = self.pixmap.scaled(
                    draw_w, draw_h, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                self._cached_size = target_size
            painter.drawPixmap(x, y, self._cached_pix)
        else:
            painter.drawPixmap(x, y, draw_w, draw_h, self.pixmap)


if __name__ == "__main__":
    qt_app = QApplication(sys.argv)
    doc_name, pix = render_cdw_to_pixmap(dpi=500)

    win = QMainWindow()
    win.setWindowTitle(f"Предпросмотр чертежа — {doc_name}")
    win.resize(960, 700)

    central = QWidget()
    layout = QVBoxLayout(central)
    hint = QLabel("Колёсико — масштаб | Левая кнопка — перетаскивание | Двойной клик — сброс вида")
    hint.setStyleSheet("color: #475569; padding: 4px 8px; font-weight: 500;")
    layout.addWidget(hint)

    preview = SheetPreviewWidget(pix)
    layout.addWidget(preview, 1)

    win.setCentralWidget(central)
    win.show()
    sys.exit(qt_app.exec())
