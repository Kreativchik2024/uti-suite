"""Очередь брака «занести на сайт?» — одна на окно Камеры (вместо отдельного окна на каждую ошибку).

Камера не прошла — запись встаёт в очередь (в памяти, до закрытия программы); полоса в окне показывает
«Брак: N не оформлено». «Оформить» открывает окно брака для первой в очереди, «Пропустить» — убирает её.
Та же камера, упавшая повторно, не дублируется: остаётся одна запись с последней ошибкой.
Логика записи на сайт — прежняя (SiteMixin._send_defect)."""


def needs_entry(info, site_enabled):
    """Спрашивать ли про брак: не спрашиваем, если сайт выключен, номер не прочитан, «Стоп», ошибка входа
    (камера уже прошита / не тот пароль — это не брак камеры)."""
    sn = (info or {}).get("serial", "")
    err = (info or {}).get("error", "") or ""
    return bool(site_enabled and sn and err != "остановлено" and info.get("failed_step") != "login")


class DefectQueue:
    def __init__(self):
        self.items = []

    def __len__(self):
        return len(self.items)

    def push(self, info):
        """Добавить камеру. Уже есть в очереди (тот же S/N) — обновить ошибку, место в очереди прежнее."""
        sn = info.get("serial", "")
        for i, it in enumerate(self.items):
            if it.get("serial", "") == sn:
                self.items[i] = dict(info)
                return False
        self.items.append(dict(info))
        return True

    def first(self):
        return self.items[0] if self.items else None

    def find(self, serial: str) -> dict | None:
        return next((item for item in self.items if item.get("serial") == serial), None)

    def discard(self, entry: dict) -> None:
        """Не удалять новую ошибку той же камеры, пришедшую, пока открыта форма."""
        self.items[:] = [item for item in self.items if item is not entry]

    def pop(self):
        """Убрать первую (оформлена или пропущена) и вернуть её."""
        return self.items.pop(0) if self.items else None

    def label(self):
        return f"Брак: {len(self.items)} не оформлено" if self.items else ""
