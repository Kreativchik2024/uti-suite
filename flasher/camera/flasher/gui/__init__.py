"""Графический интерфейс Camera Flasher (PySide6).

Пакет разбит на модули (окно — main_window + миксины window_*).
Прежние имена `gui.X` реэкспортируются отсюда для совместимости."""

from .common import (  # noqa: F401
    theme, C, QSS, KIND_COLORS, card, caption, available_geometry, scrollable,
    FitDialog, fmt_time, dark_titlebar,
)
from .widgets import (Toggle, Ring, Stat, StageItem, FileRow, TitleBar)  # noqa: F401
from .dialogs import (SettingsDialog, SiteSettingsBox, FaultCodeCombo, DefectDialog, OperatorDialog)  # noqa: F401
from .site_threads import (shared_login, team_label, SiteLookupThread, SiteFlushThread, queue_reason)  # noqa: F401
from .review import (ImageTile, ImageViewer, ReviewDialog)  # noqa: F401
from .training import (TrainingDialog)  # noqa: F401
from .workers import (SOUNDS, _sound_lock, play_sound, Bridge, Worker, Pinger, ProfileThread, SyncThread)  # noqa: F401
from .window_view import (FW_TITLES, fw_summary)  # noqa: F401
from .registry import (_write_registry, save_registry_file)  # noqa: F401
from .main_window import (MainWindow, show_main, make_app, run)  # noqa: F401
