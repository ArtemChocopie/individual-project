import os
import sys
import ctypes
from ctypes import wintypes
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QImage, QPixmap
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
"""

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
    finished_signal = Signal(dict)

    def __init__(self, cdw_path):
        super().__init__()
        self.cdw_path = cdw_path

    def run(self):
        res = core.inspect_cdw(self.cdw_path)
        self.finished_signal.emit(res)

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
                from PySide6.QtGui import QIcon
                self.setWindowIcon(QIcon(icon_path))
                break

        self.resize(1120, 680)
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

        v_head = QLabel("Трансляция рабочего окна КОМПАС-3D и предпросмотр детали")
        v_head.setObjectName("PanelHeader")
        right_lay.addWidget(v_head)

        self.preview_lbl = QLabel("Здесь появится живая трансляция построения 3D-детали")
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        self.preview_lbl.setStyleSheet("background-color: #E3E7EC; color: #555E68; font-size: 10pt;")
        right_lay.addWidget(self.preview_lbl, 1)

        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(10, 6, 10, 6)
        self.btn_open_folder = QPushButton("Открыть папку с моделью")
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self.open_output_folder)
        bottom_bar.addStretch()
        bottom_bar.addWidget(self.btn_open_folder)
        right_lay.addLayout(bottom_bar)

        splitter.addWidget(right_card)
        splitter.setSizes([430, 690])

        self.stream_timer = QTimer(self)
        self.stream_timer.timeout.connect(self.update_live_preview)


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
        self.diag_box.setText("⏳ Проверка чертежа в КОМПАС-3D...")
        self.status_badge.setText("Проверка видов...")
        self.inspect_worker = InspectWorker(cdw_path)
        self.inspect_worker.finished_signal.connect(self.on_inspect_done)
        self.inspect_worker.start()

    def on_inspect_done(self, res):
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

    def update_live_preview(self):
        pm = capture_kompas_pixmap(int(self.winId()))
        if pm and not pm.isNull():
            self.last_pixmap = pm
            scaled = pm.scaled(self.preview_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview_lbl.setPixmap(scaled)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.last_pixmap and not self.last_pixmap.isNull():
            scaled = self.last_pixmap.scaled(self.preview_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview_lbl.setPixmap(scaled)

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

