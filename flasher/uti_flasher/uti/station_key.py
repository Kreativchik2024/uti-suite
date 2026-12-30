"""Ключ станции (сайт учёта → «Станции»): один на компьютер, общий для разделов «Камера» и «Модуль связи».

Вводится в окне «Лицензия»: проверяется на сайте (GET /api/station/ping) и записывается в настройки обоих
разделов — там он хранится зашифрованным (DPAPI). Неверный ключ (сайт ответил отказом) не сохраняется;
сайт недоступен — ключ сохраняется с предупреждением (проверится при первой связи).
"""


class StationKeyError(RuntimeError):
    pass


def _camera_settings():
    from flasher.settings import Settings
    return Settings.load()


def hint():
    """Последние 4 знака сохранённого ключа или '' — ключ не задан."""
    try:
        key = (_camera_settings().site_key or "").strip()
    except Exception:                                       # noqa: BLE001 — настройки битые/недоступны
        key = ""
    if not key:
        try:
            from manet.line import load_settings
            key = (load_settings()[0].site_key or "").strip()
        except Exception:                                   # noqa: BLE001
            key = ""
    return key[-4:] if key else ""


def check_and_save(key):
    """Проверить ключ на сайте и сохранить для обоих разделов. Возвращает текст результата.
    StationKeyError — ключ пустой, сайт отказал или не удалось сохранить."""
    key = (key or "").strip()
    if not key:
        raise StationKeyError("вставьте ключ станции")
    from flasher.site import Site, SiteError
    s = _camera_settings()
    if not (s.site_url or "").strip():
        raise StationKeyError("не указан адрес сайта (раздел «Камера» → Настройки → «Сайт учёта»)")
    probe = type("S", (), {"site_url": s.site_url, "site_key": key})()
    note = "ключ проверен на сайте"
    try:
        Site(probe, timeout=8).ping()
    except SiteError as e:
        if not e.offline:
            raise StationKeyError(f"сайт не принял ключ: {e}") from None
        note = f"сайт сейчас недоступен ({e}) — ключ сохранён, проверится при первой связи"
    try:
        s.site_key = key
        s.save()                                            # в settings.json — зашифрован (DPAPI)
        from manet.line import load_settings, save_settings
        t, gui = load_settings()
        t.site_key = key
        save_settings(t, gui, only=("site_key",))
    except (OSError, ValueError) as e:
        raise StationKeyError(f"ключ не сохранён: {e}") from None
    return f"Ключ станции …{key[-4:]} сохранён для разделов «Камера» и «Модуль связи»: {note}"
