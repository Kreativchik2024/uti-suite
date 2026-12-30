"""Сохранение реестра паспортов в файл."""

import os


def _write_registry(text, path, csv_mode):
    if csv_mode:
        import csv
        rows = [line.split("\t") for line in text.splitlines() if line.strip()]
        with open(path, "w", encoding="utf-8-sig", newline="") as f:   # BOM + «;» — русский Excel
            csv.writer(f, delimiter=";").writerows(rows)
    else:
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(text)


def save_registry_file(text, path, csv_mode=False):
    """Сохраняет список прошитых камер. Нет прав на выбранное место (защищённая папка,
    файл открыт в Excel, только чтение) — пробует то же имя с «(2)», потом «Документы\\Camera
    Flasher», домашнюю папку и временную. Возвращает (куда сохранено | None, причина отказа)."""
    import tempfile
    base, ext = os.path.splitext(path)
    name = os.path.basename(path)
    candidates = [path, f"{base} (2){ext}"]
    docs = os.path.join(os.path.expanduser("~"), "Documents", "Camera Flasher")
    candidates += [os.path.join(docs, name), os.path.join(os.path.expanduser("~"), name),
                   os.path.join(tempfile.gettempdir(), name)]
    why = ""
    for p in candidates:
        try:
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            _write_registry(text, p, csv_mode)
            return p, why
        except OSError as e:
            if not why:
                why = "нет прав на запись" if isinstance(e, PermissionError) else str(e)
    return None, why
