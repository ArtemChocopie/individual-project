import os
import sys
import ctypes
from ctypes import wintypes
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPointF
from PySide6.QtGui import QImage, QPixmap, QPainter, QColor, QIcon
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QFileDialog, QTextEdit, QFrame, QSplitter, QComboBox
)
import core

KOMPAS_QSS = """
QMainWindow, QWidget {
    background-color: #EFEFEF;
    color: #262626;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QFrame#TopRibbon {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F8F8F8, stop:1 #E4E4E4);
    border-bottom: 1px solid #C2C2C2;
}
QFrame#PanelCard {
    background-color: #FFFFFF;
    border: 1px solid #CCCCCC;
}
QLabel#PanelHeader {
    background-color: #4A4D52;
    color: #FFFFFF;
    font-weight: 600;
    padding: 5px 10px;
}
QLabel#SectionTitle {
    color: #1E6BB8;
    font-weight: 600;
    padding-top: 4px;
}
QLineEdit {
    background-color: #FFFFFF;
    border: 1px solid #BDBDBD;
    padding: 4px 6px;
    selection-background-color: #1E6BB8;
}
QLineEdit:focus {
    border: 1px solid #1E6BB8;
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FAFAFA, stop:1 #E6E6E6);
    border: 1px solid #B8B8B8;
    padding: 5px 12px;
    color: #222222;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #EAF3FC, stop:1 #D5E8FA);
    border: 1px solid #1E6BB8;
}
QPushButton:pressed {
    background-color: #C7E0F7;
}
QPushButton:disabled {
    background-color: #E8E8E8;
    color: #999999;
    border: 1px solid #D0D0D0;
}
QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2B7CD3, stop:1 #1B5FA8);
    border: 1px solid #164E8A;
    color: #FFFFFF;
    font-weight: 600;
    padding: 7px 14px;
}
QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3789E0, stop:1 #216BB8);
}
QPushButton#PrimaryBtn:disabled {
    background: #B8C8D8;
    border: 1px solid #A4B4C4;
    color: #F4F4F4;
}
QTextEdit#LogBox {
    background-color: #FAFAFA;
    border: 1px solid #CCCCCC;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 8.5pt;
    color: #333333;
}
QFrame#PipFrame {
    background-color: #FFFFFF;
    border: 1px solid #B0B7C3;
    border-radius: 4px;
}
QFrame#PipFrame:hover {
    border: 1px solid #7A869A;
}

"""

class SheetPreviewWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap = None
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag_start = None
        self._cached_size = None
        self._cached_pix = None
        self.interactive = True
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
        margin = 16.0 if self.interactive else 6.0
        avail_w = max(self.width() - margin * 2, 20.0)
        avail_h = max(self.height() - margin * 2, 20.0)
        return min(avail_w / self.pixmap.width(), avail_h / self.pixmap.height())

    def wheelEvent(self, event):
        if not self.interactive or not self.pixmap or self.pixmap.isNull():
            event.ignore()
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
        if not self.interactive:
            event.ignore()
            return
        if event.button() == Qt.LeftButton and self.pixmap and not self.pixmap.isNull():
            self._drag_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if not self.interactive:
            event.ignore()
            return
        if self._drag_start is not None:
            self.pan += event.position() - self._drag_start
            self._drag_start = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if not self.interactive:
            event.ignore()
            return
        if event.button() == Qt.LeftButton:
            self._drag_start = None
            self.setCursor(Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
        if not self.interactive:
            event.ignore()
            return
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor(232, 236, 241))

        if not self.pixmap or self.pixmap.isNull():
            painter.setPen(QColor(100, 110, 122))
            txt = "Выберите чертёж .cdw для предпросмотра" if self.interactive else "2D-чертёж"
            painter.drawText(self.rect(), Qt.AlignCenter, txt)
            return

        pw, ph = self.pixmap.width(), self.pixmap.height()
        z = self.zoom if self.interactive else 1.0
        p = self.pan if self.interactive else QPointF(0, 0)
        scale = self._fit_scale() * z
        draw_w = max(1, int(round(pw * scale)))
        draw_h = max(1, int(round(ph * scale)))

        x = int(round((self.width() - draw_w) * 0.5 + p.x()))
        y = int(round((self.height() - draw_h) * 0.5 + p.y()))

        if self.interactive:
            painter.fillRect(x + 4, y + 4, draw_w, draw_h, QColor(198, 204, 214))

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
class PipOverlayFrame(QFrame):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PipFrame")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Нажмите, чтобы поменять местами чертёж и 3D-модель")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)

        self.content_holder = QVBoxLayout()
        self.content_holder.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self.content_holder, 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
            event.accept()
        else:
            super().mousePressEvent(event)

class PipViewport(QWidget):
    mode_changed = Signal(str)

    def __init__(self, drawing_widget, view3d_widget, parent=None):
        super().__init__(parent)
        self.drawing_widget = drawing_widget
        self.view3d_widget = view3d_widget
        self.pip_enabled = False
        self.main_mode = "2D"

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.pip_box = PipOverlayFrame(self)
        self.pip_box.clicked.connect(self.swap_views)
        self.pip_box.hide()

        self._apply_layout()

    def set_build_active(self, active):
        self.pip_enabled = active
        self.main_mode = "3D" if active else "2D"
        self._apply_layout()

    def swap_views(self):
        if not self.pip_enabled:
            return
        self.main_mode = "2D" if self.main_mode == "3D" else "3D"
        self._apply_layout()

    def _apply_layout(self):
        while self.main_layout.count():
            self.main_layout.takeAt(0)
        while self.pip_box.content_holder.count():
            self.pip_box.content_holder.takeAt(0)

        if not self.pip_enabled:
            self.pip_box.hide()
            self.drawing_widget.interactive = True
            self.main_layout.addWidget(self.drawing_widget)
            self.view3d_widget.hide()
            self.drawing_widget.show()
            self.mode_changed.emit("2D_ONLY")
            return

        if self.main_mode == "3D":
            self.drawing_widget.interactive = False
            self.main_layout.addWidget(self.view3d_widget)
            self.pip_box.content_holder.addWidget(self.drawing_widget)
        else:
            self.drawing_widget.interactive = True
            self.main_layout.addWidget(self.drawing_widget)
            self.pip_box.content_holder.addWidget(self.view3d_widget)

        self.drawing_widget.show()
        self.view3d_widget.show()
        self.pip_box.show()
        self.pip_box.raise_()
        self._reposition_pip()
        self.mode_changed.emit(self.main_mode)

    def _reposition_pip(self):
        if not self.pip_box.isVisible():
            return

        # Вычисляем пропорции содержимого миниатюры (чертежа или 3D-окна)
        aspect = 1.35
        if self.main_mode == "3D":
            pix = self.drawing_widget.pixmap
            if pix and not pix.isNull() and pix.height() > 0:
                aspect = pix.width() / float(pix.height())
            else:
                aspect = 0.72
        else:
            pm = self.view3d_widget.pixmap()
            if pm and not pm.isNull() and pm.height() > 0:
                aspect = pm.width() / float(pm.height())

        # Ограничиваем максимальную сторону миниатюры и подгоняем под пропорции листа
        max_side = max(165, min(230, int(min(self.width(), self.height()) * 0.34)))
        if aspect >= 1.0:
            pw = max_side
            ph = max(95, int(round(max_side / aspect)))
        else:
            ph = max_side
            pw = max(95, int(round(max_side * aspect)))

        margin = 12
        # Правый верхний угол
        self.pip_box.setGeometry(self.width() - pw - margin, margin, pw, ph)
        self.pip_box.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reposition_pip()

def capture_kompas_pixmap(my_hwnd=0):
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    main_hwnds = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def enum_main(hwnd, _):
        if hwnd == my_hwnd or not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.upper()
            if ("КОМПАС-3D" in title or "KOMPAS-3D" in title) and "ГЕНЕРАТОР" not in title:
                r = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                if (r.right - r.left) > 300 and (r.bottom - r.top) > 300:
                    main_hwnds.append(hwnd)
                    return False
        return True

    user32.EnumWindows(EnumWindowsProc(enum_main), 0)
    if not main_hwnds:
        return None

    hwnd = main_hwnds[0]
    # Проверяем с коротким таймаутом (80 мс), не занят ли GUI КОМПАСа созданием документа
    res_ping = wintypes.DWORD()
    if user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0x0002, 80, ctypes.byref(res_ping)) == 0:
        return None

    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 100 or h <= 100:
        return None

    hwnd_dc = user32.GetWindowDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
    old_bmp = gdi32.SelectObject(mem_dc, bmp)
    user32.PrintWindow(hwnd, mem_dc, 2)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32

    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)

    gdi32.SelectObject(mem_dc, old_bmp)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, hwnd_dc)

    img = QImage(buf.raw, w, h, w * 4, QImage.Format_ARGB32).copy()

    mid_y = h // 2
    left_x = int(w * 0.17)
    for x in range(int(w * 0.15), int(w * 0.45)):
        c = img.pixelColor(x, mid_y)
        if 180 <= c.red() <= 228 and 180 <= c.green() <= 228 and 180 <= c.blue() <= 232:
            left_x = x + 26
            break

    mid_x = (left_x + w) // 2
    top_y = int(h * 0.16)
    for y in range(int(h * 0.12), int(h * 0.35)):
        c = img.pixelColor(mid_x, y)
        if 185 <= c.red() <= 228 and 185 <= c.green() <= 228 and 185 <= c.blue() <= 232:
            top_y = y + 8
            break

    bot_y = h - 14
    for y in range(h - 6, int(h * 0.78), -1):
        c = img.pixelColor(mid_x, y)
        if 185 <= c.red() <= 228 and 185 <= c.green() <= 228 and 185 <= c.blue() <= 232:
            bot_y = y - 2
            break

    right_x = w - 16
    cw = max(120, right_x - left_x)
    ch = max(120, bot_y - top_y)
    return QPixmap.fromImage(img.copy(left_x, top_y, cw, ch))

class InspectWorker(QThread):
    finished_signal = Signal(dict, bytes)

    def __init__(self, cdw_path):
        super().__init__()
        self.cdw_path = cdw_path

    def run(self):
        res = core.inspect_cdw(self.cdw_path, preview_dpi=500)
        self.finished_signal.emit(res, res.get('png_bytes', b""))

class BuildWorker(QThread):
    log_signal = Signal(str)
    step_signal = Signal(str)
    done_signal = Signal(bool, str)

    def __init__(self, cdw_path, out_path):
        super().__init__()
        self.cdw_path = cdw_path
        self.out_path = out_path

    def run(self):
        try:
            saved = core.build_3d_from_cdw(
                self.cdw_path,
                self.out_path,
                log_cb=self.log_signal.emit,
                step_cb=self.step_signal.emit
            )
            self.done_signal.emit(True, saved)
        except Exception as e:
            self.done_signal.emit(False, str(e))
class KompasConverterWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("КОМПАС-3D — Генератор 3D-детали по чертежу (2D → 3D)")
        base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        for ico_name in ("app_icon.ico", "icon.ico"):
            icon_path = os.path.join(base_dir, ico_name)
            if os.path.exists(icon_path):
                self.setWindowIcon(QIcon(icon_path))
                break

        self.resize(1180, 700)
        self.setStyleSheet(KOMPAS_QSS)
        self.last_output = None
        self.last_pixmap = None

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        ribbon = QFrame()
        ribbon.setObjectName("TopRibbon")
        ribbon_lay = QHBoxLayout(ribbon)
        ribbon_lay.setContentsMargins(12, 8, 12, 8)
        title_lbl = QLabel("КОМПАС-3D  |  Автоматическое построение 3D-модели по 3 проекциям")
        title_lbl.setStyleSheet("font-weight: 600; font-size: 10pt; color: #1F2328;")
        ribbon_lay.addWidget(title_lbl)
        ribbon_lay.addStretch()

        fps_lbl = QLabel("Трансляция:")
        fps_lbl.setStyleSheet("color: #444444; margin-right: 4px;")
        ribbon_lay.addWidget(fps_lbl)

        self.fps_combo = QComboBox()
        self.fps_combo.addItem("0.03125 сек (~32 FPS)", 31)
        self.fps_combo.addItem("0.0625 сек (~16 FPS)", 62)
        self.fps_combo.addItem("0.125 сек (~8 FPS)", 125)
        self.fps_combo.addItem("0.25 сек (4 FPS)", 250)
        self.fps_combo.addItem("0.5 сек (баланс)", 500)
        self.fps_combo.addItem("1.0 сек (слабый ПК)", 1000)
        self.fps_combo.addItem("Только финал (выкл)", 0)
        self.fps_combo.setCurrentIndex(2)
        self.fps_combo.setStyleSheet("background-color: #FFFFFF; border: 1px solid #BDBDBD; padding: 3px 8px; margin-right: 12px;")
        self.fps_combo.currentIndexChanged.connect(self.on_fps_changed)
        ribbon_lay.addWidget(self.fps_combo)

        self.status_badge = QLabel("Ожидание выбора чертежа")
        self.status_badge.setStyleSheet("color: #555555; font-weight: 600;")
        ribbon_lay.addWidget(self.status_badge)
        root_layout.addWidget(ribbon)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(4)
        root_layout.addWidget(splitter, 1)

        left_card = QFrame()
        left_card.setObjectName("PanelCard")
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(0)

        p_head = QLabel("Параметры и диагностика чертежа")
        p_head.setObjectName("PanelHeader")
        left_lay.addWidget(p_head)

        form_box = QWidget()
        form_lay = QVBoxLayout(form_box)
        form_lay.setContentsMargins(12, 10, 12, 12)
        form_lay.setSpacing(8)

        hint_frame = QFrame()
        hint_frame.setStyleSheet("background-color: #FFFDF5; border: 1px solid #E5C365; padding: 6px;")
        hint_lay = QVBoxLayout(hint_frame)
        hint_lay.setContentsMargins(6, 4, 6, 4)
        hint_lbl = QLabel(
            "<b>Требования к чертежу (.cdw):</b><br>"
            "• Ровно <b>3 ортогональных вида</b> по ЕСКД (главный, сверху, слева).<br>"
            "• Без разрезов, сечений, выносных элементов и изометрии.<br>"
            "• Контур — основная линия, скрытые отверстия — штриховая."
        )
        hint_lbl.setWordWrap(True)
        hint_lay.addWidget(hint_lbl)
        form_lay.addWidget(hint_frame)

        lbl_src = QLabel("1. Исходный чертёж (.cdw):")
        lbl_src.setObjectName("SectionTitle")
        form_lay.addWidget(lbl_src)

        src_row = QHBoxLayout()
        self.cdw_edit = QLineEdit()
        self.cdw_edit.setPlaceholderText("Выберите файл .cdw или нажмите «Из КОМПАСа»...")
        btn_browse = QPushButton("Обзор...")
        btn_browse.clicked.connect(self.browse_cdw)
        btn_active = QPushButton("Из КОМПАСа")
        btn_active.clicked.connect(self.load_active_cdw)
        src_row.addWidget(self.cdw_edit, 1)
        src_row.addWidget(btn_browse)
        src_row.addWidget(btn_active)
        form_lay.addLayout(src_row)

        lbl_diag = QLabel("2. Мгновенная проверка видов:")
        lbl_diag.setObjectName("SectionTitle")
        form_lay.addWidget(lbl_diag)

        self.diag_box = QLabel("Чертёж ещё не проверен.")
        self.diag_box.setWordWrap(True)
        self.diag_box.setStyleSheet("background-color: #F7F7F7; border: 1px solid #D4D4D4; padding: 8px;")
        form_lay.addWidget(self.diag_box)

        lbl_out = QLabel("3. Сохранить 3D-деталь (.m3d):")
        lbl_out.setObjectName("SectionTitle")
        form_lay.addWidget(lbl_out)

        out_row = QHBoxLayout()
        self.out_edit = QLineEdit(os.path.abspath("output.m3d"))
        btn_out = QPushButton("Куда...")
        btn_out.clicked.connect(self.browse_out)
        out_row.addWidget(self.out_edit, 1)
        out_row.addWidget(btn_out)
        form_lay.addLayout(out_row)

        self.btn_build = QPushButton("▶  Построить 3D-деталь")
        self.btn_build.setObjectName("PrimaryBtn")
        self.btn_build.clicked.connect(self.start_build)
        form_lay.addWidget(self.btn_build)

        lbl_log = QLabel("Журнал операций:")
        lbl_log.setObjectName("SectionTitle")
        form_lay.addWidget(lbl_log)

        self.log_edit = QTextEdit()
        self.log_edit.setObjectName("LogBox")
        self.log_edit.setReadOnly(True)
        form_lay.addWidget(self.log_edit, 1)

        left_lay.addWidget(form_box, 1)
        splitter.addWidget(left_card)

        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        right_lay = QVBoxLayout(right_card)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        self.v_head = QLabel("Предпросмотр исходного чертежа (.cdw)")
        self.v_head.setObjectName("PanelHeader")
        right_lay.addWidget(self.v_head)

        self.sheet_preview = SheetPreviewWidget()
        self.preview_lbl = QLabel("⏳ Инициализация 3D-сцены в КОМПАС-3D...")
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        self.preview_lbl.setStyleSheet("background-color: #E3E7EC; color: #555E68; font-size: 9.5pt;")

        self.pip_viewport = PipViewport(self.sheet_preview, self.preview_lbl)
        self.pip_viewport.mode_changed.connect(self._on_viewport_mode_changed)
        right_lay.addWidget(self.pip_viewport, 1)

        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(10, 6, 10, 6)
        self.hint_pip_lbl = QLabel("Колёсико — масштаб, ЛКМ — сдвиг, 2×клик — сброс")
        self.hint_pip_lbl.setStyleSheet("color: #666666; font-size: 8.5pt;")
        bottom_bar.addWidget(self.hint_pip_lbl)
        bottom_bar.addStretch()

        self.btn_open_folder = QPushButton("Открыть папку с моделью")
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self.open_output_folder)
        bottom_bar.addWidget(self.btn_open_folder)
        right_lay.addLayout(bottom_bar)

        splitter.addWidget(right_card)
        splitter.setSizes([420, 760])

        self.stream_timer = QTimer(self)
        self.stream_timer.timeout.connect(self.update_live_preview)

    def _on_viewport_mode_changed(self, mode):
        if mode == "2D_ONLY":
            self.v_head.setText("Предпросмотр исходного чертежа (.cdw)")
            self.hint_pip_lbl.setText("Колёсико — масштаб, ЛКМ — сдвиг, 2×клик — сброс")
        elif mode == "3D":
            self.v_head.setText("Живая трансляция 3D-детали (миниатюра слева внизу — исходный чертёж)")
            self.hint_pip_lbl.setText("Нажмите на миниатюру в правом верхнем углу, чтобы развернуть 2D-чертёж")
        elif mode == "2D":
            self.v_head.setText("Предпросмотр 2D-чертежа (миниатюра слева внизу — 3D-деталь)")
            self.hint_pip_lbl.setText("Колёсико — масштаб, ЛКМ — сдвиг | Клик по миниатюре — вернуть 3D")
        self._refresh_3d_pixmap()

    def log(self, text):
        self.log_edit.append(text)

    def browse_cdw(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите чертёж КОМПАС-3D", "", "Чертежи КОМПАС (*.cdw)")
        if path:
            self.cdw_edit.setText(os.path.abspath(path))
            base = os.path.splitext(os.path.abspath(path))[0]
            self.out_edit.setText(base + ".m3d")
            self.run_inspection(path)

    def load_active_cdw(self):
        self.cdw_edit.clear()
        self.run_inspection(None)

    def browse_out(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить 3D-модель", self.out_edit.text(), "Деталь КОМПАС (*.m3d)")
        if path:
            self.out_edit.setText(os.path.abspath(path))

    def run_inspection(self, cdw_path):
        self.pip_viewport.set_build_active(False)
        self.sheet_preview.set_pixmap(None)
        self.diag_box.setText("⏳ Проверка чертежа и подготовка предпросмотра...")
        self.status_badge.setText("Проверка видов...")
        self.inspect_worker = InspectWorker(cdw_path)
        self.inspect_worker.finished_signal.connect(self.on_inspect_done)
        self.inspect_worker.start()

    def on_inspect_done(self, res, png_bytes):
        if png_bytes:
            pix = QPixmap()
            if pix.loadFromData(png_bytes):
                self.sheet_preview.set_pixmap(pix)
                self.pip_viewport._reposition_pip()

        if res.get('doc_path') and not self.cdw_edit.text():
            self.cdw_edit.setText(res['doc_path'])
            base = os.path.splitext(res['doc_path'])[0]
            self.out_edit.setText(base + ".m3d")

        lines_html = []
        for v in res.get('views', []):
            icon = "✔" if v['role'] != 'UNKNOWN' else "⚠"
            lines_html.append(
                f"{icon} <b>{v['label']}</b> — «{v['name']}» ({v['w']}×{v['h']} мм, элементов: {v['lines_count']})"
            )

        if res.get('ok'):
            self.diag_box.setStyleSheet("background-color: #F2FBF4; border: 1px solid #5CB85C; padding: 8px;")
            self.diag_box.setText("<b>Чертёж прошёл проверку!</b><br>" + "<br>".join(lines_html))
            self.status_badge.setText("✔ Готово к построению")
            self.status_badge.setStyleSheet("color: #2E7D32; font-weight: 600;")
        else:
            err = res.get('error', 'Ошибка структуры видов')
            self.diag_box.setStyleSheet("background-color: #FFF4F4; border: 1px solid #D9534F; padding: 8px;")
            details = ("<br>" + "<br>".join(lines_html)) if lines_html else ""
            self.diag_box.setText(f"<b>✖ {err}</b>{details}")
            self.status_badge.setText("✖ Ошибка проверки")
            self.status_badge.setStyleSheet("color: #C62828; font-weight: 600;")

    def start_build(self):
        cdw_path = self.cdw_edit.text().strip() or None
        out_path = self.out_edit.text().strip() or os.path.abspath("output.m3d")
        self.log_edit.clear()
        self.last_pixmap = None

        self.preview_lbl.setPixmap(QPixmap())
        self.preview_lbl.setText("⏳ Инициализация 3D-сцены в КОМПАС-3D...")
        self.pip_viewport.set_build_active(True)

        self.btn_build.setEnabled(False)
        self.btn_open_folder.setEnabled(False)
        self.status_badge.setText("⚙ Построение 3D-модели...")
        self.status_badge.setStyleSheet("color: #1E6BB8; font-weight: 600;")

        self.build_worker = BuildWorker(cdw_path, out_path)
        self.build_worker.log_signal.connect(self.log)
        self.build_worker.step_signal.connect(self.on_build_step)
        self.build_worker.done_signal.connect(self.on_build_done)
        self.build_worker.start()

    def on_fps_changed(self):
        interval = self.fps_combo.currentData()
        if self.stream_timer.isActive():
            if interval and interval > 0:
                self.stream_timer.start(interval)
            else:
                self.stream_timer.stop()

    def on_build_step(self, step_msg):
        self.status_badge.setText(f"⚙ {step_msg}")
        interval = self.fps_combo.currentData()
        if interval and interval > 0:
            if not self.stream_timer.isActive():
                self.stream_timer.start(interval)
            self.update_live_preview()

    def _refresh_3d_pixmap(self):
        if self.last_pixmap and not self.last_pixmap.isNull() and self.preview_lbl.isVisible():
            target_sz = self.preview_lbl.size()
            if target_sz.width() > 10 and target_sz.height() > 10:
                scaled = self.last_pixmap.scaled(target_sz, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.preview_lbl.setPixmap(scaled)
                self.pip_viewport._reposition_pip()

    def update_live_preview(self):
        pm = capture_kompas_pixmap(int(self.winId()))
        if pm and not pm.isNull():
            self.last_pixmap = pm
            self._refresh_3d_pixmap()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_3d_pixmap()

    def on_build_done(self, success, info):
        self.stream_timer.stop()
        self.update_live_preview()
        self.btn_build.setEnabled(True)
        self.raise_()
        self.activateWindow()
        if success:
            self.last_output = info
            self.btn_open_folder.setEnabled(True)
            self.status_badge.setText("✔ Модель успешно построена")
            self.status_badge.setStyleSheet("color: #2E7D32; font-weight: 600;")
        else:
            self.log(f"[ОШИБКА] {info}")
            self.status_badge.setText("✖ Ошибка построения")
            self.status_badge.setStyleSheet("color: #C62828; font-weight: 600;")

    def open_output_folder(self):
        if self.last_output and os.path.exists(self.last_output):
            os.startfile(os.path.dirname(self.last_output))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = KompasConverterWindow()
    win.show()
    sys.exit(app.exec())