"""Camera Flasher — поточная прошивка и настройка камер (дневная камера + тепловизор) через API.

Версия: 1.1, 1.2, 1.3… — увеличивается при каждой правке программы (что изменилось — в CHANGELOG.md).
Сборка: дата и время сборки, build.ps1 записывает их в flasher/_build.py — видно, когда собрано.
"""

__version__ = "1.58"
__author__ = "Смирнов Александр"

try:
    from ._build import BUILD
except ImportError:          # запуск из исходников без сборки
    BUILD = ""


def version_string():
    return f"{__version__} · сборка {BUILD}" if BUILD else __version__
