from __future__ import annotations

from typing import Any, Dict, List
from collections import Counter, defaultdict
from pathlib import Path
import io

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from openpyxl import Workbook
from openpyxl.utils import get_column_letter


FONT_REGULAR_NAME = "DejaVuSans"
FONT_BOLD_NAME = "DejaVuSans-Bold"

FONT_REGULAR_FILE = "DejaVuSans.ttf"
FONT_BOLD_FILE = "DejaVuSans-Bold.ttf"


def _find_app_dir(start: Path) -> Path:
    
    for p in [start, *start.parents]:
        cand = p / "app"
        if cand.is_dir():
            return cand
    raise FileNotFoundError(
        "Не удалось найти папку 'app' вверх по дереву от файла модуля. "
        "Проверьте структуру проекта."
    )


def _fonts_dir() -> Path:
    module_dir = Path(__file__).resolve().parent
    app_dir = _find_app_dir(module_dir)
    fd = app_dir / "fonts"
    if not fd.is_dir():
        raise FileNotFoundError(
            f"Не найдена папка со шрифтами: {fd}. "
            "Ожидается weapon-detector/app/fonts"
        )
    return fd


def _register_fonts_or_raise() -> tuple[str, str]:
   
    fonts_dir = _fonts_dir()

    regular_path = fonts_dir / FONT_REGULAR_FILE
    bold_path = fonts_dir / FONT_BOLD_FILE

    if not regular_path.exists():
        raise FileNotFoundError(
            f"Не найден шрифт для кириллицы: {regular_path}. "
            f"Положите {FONT_REGULAR_FILE} в weapon-detector/app/fonts"
        )

    registered = set(pdfmetrics.getRegisteredFontNames())

    if FONT_REGULAR_NAME not in registered:
        pdfmetrics.registerFont(TTFont(FONT_REGULAR_NAME, str(regular_path)))

    if bold_path.exists():
        if FONT_BOLD_NAME not in registered:
            pdfmetrics.registerFont(TTFont(FONT_BOLD_NAME, str(bold_path)))
        bold_name = FONT_BOLD_NAME
    else:
        bold_name = FONT_REGULAR_NAME  

    return FONT_REGULAR_NAME, bold_name


def build_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(rows)
    by_class = Counter()
    conf_sum = defaultdict(float)
    conf_cnt = Counter()
    latency_vals = []
    frames_vals = []

    for r in rows:
        latency_vals.append(float(r.get("latency_ms", 0) or 0))
        frames_vals.append(int(r.get("frames_processed", 0) or 0))
        for d in r.get("detections", []):
            cls = d.get("class_name", "unknown")
            by_class[cls] += 1
            conf_sum[cls] += float(d.get("confidence", 0) or 0)
            conf_cnt[cls] += 1

    avg_latency = sum(latency_vals) / total if total else 0.0
    avg_frames = sum(frames_vals) / total if total else 0.0

    avg_conf = {}
    for cls, c in conf_cnt.items():
        avg_conf[cls] = conf_sum[cls] / c if c else 0.0

    return {
        "total_requests": total,
        "avg_latency_ms": avg_latency,
        "avg_frames_processed": avg_frames,
        "by_class": by_class,
        "avg_conf_by_class": avg_conf,
    }


def make_pdf_report(rows: List[Dict[str, Any]]) -> bytes:
    stats = build_stats(rows)

    font_regular, font_bold = _register_fonts_or_raise()

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4  

    y = h - 50
    c.setFont(font_bold, 16)
    c.drawString(40, y, "Отчёт по детекции оружия")
    y -= 30

    c.setFont(font_regular, 11)
    c.drawString(40, y, f"Всего запросов: {stats['total_requests']}")
    y -= 16
    c.drawString(40, y, f"Средняя задержка (мс): {stats['avg_latency_ms']:.2f}")
    y -= 16
    c.drawString(40, y, f"Среднее число обработанных кадров (видео): {stats['avg_frames_processed']:.2f}")
    y -= 24

    c.setFont(font_bold, 12)
    c.drawString(40, y, "Детекции по классам:")
    y -= 16
    c.setFont(font_regular, 11)

    if stats["by_class"]:
        for cls, cnt in stats["by_class"].most_common():
            avgc = stats["avg_conf_by_class"].get(cls, 0.0)
            c.drawString(60, y, f"• {cls}: {cnt} детекций (ср. уверенность {avgc:.2f})")
            y -= 14
            if y < 80:
                c.showPage()
                y = h - 50
                c.setFont(font_regular, 11)
    else:
        c.drawString(60, y, "Детекций не найдено.")
        y -= 14

    y -= 10
    c.setFont(font_bold, 12)
    c.drawString(40, y, "Последние запросы (до 20):")
    y -= 18
    c.setFont(font_regular, 9)

    for r in rows[:20]:
        timestamp = r.get("timestamp", "")
        input_type = r.get("input_type", "")
        filename = r.get("filename", "")
        det_cnt = len(r.get("detections", []))
        latency = float(r.get("latency_ms", 0) or 0)

        line = f"{timestamp} | {input_type} | {filename} | детекций={det_cnt} | {latency:.1f} мс"
        c.drawString(40, y, line[:160])
        y -= 12
        if y < 60:
            c.showPage()
            y = h - 50
            c.setFont(font_regular, 9)

    c.showPage()
    c.save()
    return buf.getvalue()


def make_xlsx_report(rows: List[Dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "История"

    headers = [
        "Время", "ID", "Тип ввода", "Файл", "Модель",
        "Порог conf", "Порог iou", "Задержка, мс", "Обработано кадров",
        "Кол-во детекций", "Детекции (JSON)", "Путь к сохранённому результату",
    ]
    ws.append(headers)

    for r in rows:
        ws.append([
            r.get("timestamp"),
            r.get("id"),
            r.get("input_type"),
            r.get("filename"),
            r.get("model"),
            r.get("conf"),
            r.get("iou"),
            r.get("latency_ms"),
            r.get("frames_processed"),
            len(r.get("detections", [])),
            str(r.get("detections", [])),
            r.get("saved_result_path"),
        ])

    # простая авто-ширина
    for col in range(1, len(headers) + 1):
        letter = get_column_letter(col)
        ws.column_dimensions[letter].width = min(60, max(12, len(headers[col - 1]) + 2))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
