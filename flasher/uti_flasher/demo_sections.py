"""Автономные сценарии. Никаких сетевых адресов, команд прошивки и рабочих счётчиков."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    title: str
    icon: str
    serial: str
    operation: str
    stages: tuple[str, ...]


SECTIONS = (
    Section("Камера", "camera", "DEMO-042", "camera_flash",
            ("Обнаружение", "Сверка версий", "Дневная камера", "Тепловизор",
             "Настройка", "Проверка снимков", "Сохранение")),
    Section("Модуль связи", "manet", "DEMO-043", "manet_flash",
            ("Обнаружение", "Сверка версий", "Прошивка", "Настройка", "Проверка узлов", "Сохранение")),
    Section("Мини-ПК", "minipc", "DEMO-044", "minipc_flash",
            ("Обнаружение", "Проверка Golden", "Запись образа", "Загрузка", "Проверка SSH", "Сохранение")),
    Section("Роутер", "router", "DEMO-045", "router_flash",
            ("Обнаружение", "Проверка архива", "Настройка", "Смена порта", "Проверка LAN", "Сохранение")),
)


def classic_page(open_section):
    """Сравнение с плитками 1.3.44 без запуска лицензирования, установки и обновлений."""
    from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget
    from uti.paths import setup
    setup()
    from uti import shell, theme
    from uti.hourchart import HourChart

    page = QWidget()
    layout = QVBoxLayout(page)
    layout.addWidget(theme.brand("У", "УТИ Флешер", "Интерфейс 1.3.44 · тестовые сценарии"))
    grid = QGridLayout()
    page.tiles = []
    for i, (key, title, hint) in enumerate(shell.SECTIONS):
        tile = shell.Tile(title, hint, theme.MONOGRAMS.get(key, ""), key)
        tile.state.setText("Открыть демо")
        tile.clicked.connect(lambda index=i: open_section(index))
        page.tiles.append(tile)
        grid.addWidget(tile, i // 4, i % 4)
    layout.addLayout(grid, 1)
    card, col = theme.card()
    col.addWidget(theme.caption("Тестовые операции за последние 12 часов"))
    page.chart = HourChart()
    col.addWidget(page.chart)
    layout.addWidget(card)
    return page
