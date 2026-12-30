"""Настройки программы: хранятся в settings.json рядом с exe (или со скриптом)."""

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields

from . import secrets

STEP_ORDER = ["login", "upgrade", "thermal", "config", "user", "ip", "zoom", "verify"]
STEP_TITLES = {
    "login": "Вход и смена пароля",
    "upgrade": "Прошивка дневной камеры",
    "thermal": "Прошивка тепловизора",
    "config": "Импорт конфигурации",
    "user": "Пользователь root",
    "ip": "Смена IP-адреса",
    "zoom": "Проверка зума и картинки",
    "verify": "Итоговая проверка",
}


def app_dir():
    """Папка программы: рядом с exe после сборки, иначе — корень проекта."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_DATA_DIR = None


def _writable(d):
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, f".write_test_{os.getpid()}")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def data_dir():
    """Где лежат настройки и журналы — первая папка, куда реально можно писать:
    %LOCALAPPDATA%\\CameraFlasher → Документы\\CameraFlasher → data рядом с exe.
    НЕ сразу рядом с exe: пересборка/обновление программы полностью заменяет её папку.
    Документы бывают закрыты антивирусом/политикой для неподписанных программ."""
    global _DATA_DIR
    if _DATA_DIR:
        return _DATA_DIR
    candidates = [os.environ.get("CAMERA_FLASHER_HOME"),
                  os.path.join(os.environ.get("LOCALAPPDATA", ""), "CameraFlasher") if os.environ.get("LOCALAPPDATA") else None,
                  os.path.join(os.path.expanduser("~"), "Documents", "CameraFlasher"),
                  os.path.join(app_dir(), "data")]
    for d in filter(None, candidates):
        if _writable(d):
            _DATA_DIR = d
            return d
    raise OSError("Нет папки, доступной для записи настроек и журналов")


# Параметры прошивки — ТОЛЬКО с сайта («Профиль камер»): в коде и в settings.json их нет.
# Пока профиль не получен, они None и прошивка не запускается (Settings.missing_params).
PROFILE_PARAMS = ("old_ip", "new_ip", "new_gw", "expected_fw_version", "require_arrow", "verify_reboot",
                  "zoom_hold", "zoom_speed", "focus_settle", "focus_timeout",
                  "upgrade_timeout", "reboot_timeout", "thermal_usb_fallback", "thermal_usb_wait")
PROFILE_TITLES = {"old_ip": "заводской IP", "new_ip": "новый IP", "new_gw": "шлюз",
                  "expected_fw_version": "версия ПО", "require_arrow": "стрелка на снимке",
                  "verify_reboot": "перезагрузка перед проверкой", "zoom_hold": "удержание зума",
                  "zoom_speed": "скорость зума", "focus_settle": "пауза до фокуса", "focus_timeout": "ожидание фокуса",
                  "upgrade_timeout": "тайм-аут прошивки", "reboot_timeout": "тайм-аут перезагрузки",
                  "thermal_usb_fallback": "тепловизор по USB", "thermal_usb_wait": "ожидание Type-C"}

# поля с секретами — в settings.json зашифрованы (DPAPI, см. secrets.py)
SECRET_FIELDS = ("factory_password", "password", "root_password", "sync_password", "site_key")


@dataclass
class Settings:
    # сеть — только с сайта (PROFILE_PARAMS)
    old_ip: str | None = None
    new_ip: str | None = None
    new_gw: str | None = None
    # по какому каналу подключаться к камере: "radio" — заводской IP (old_ip),
    # "cable" — новый IP (new_ip). Влияет на стартовый адрес и порядок поиска камеры.
    connection: str = "radio"
    # учётные записи: пароли в коде не хранятся — вводятся в настройках станции (в settings.json — DPAPI)
    admin_user: str = "admin"
    factory_password: str = ""
    password: str = ""
    root_user: str = "root"
    root_password: str = ""
    # файлы — с сайта («Профиль камер») или выбранные на этом ПК
    day_fw: str = ""
    day_cfg: str = ""
    thermal_fw: str = ""
    # проверки — только с сайта (PROFILE_PARAMS)
    expected_fw_version: str | None = None
    require_arrow: bool | None = None
    verify_reboot: bool | None = None   # перезагрузить камеру перед итоговой проверкой
    zoom_hold: float | None = None
    zoom_speed: int | None = None
    focus_settle: float | None = None   # пауза после остановки зума до первого снимка, c
    focus_timeout: float | None = None  # сколько максимум ждать фокус (пока резкость растёт), c
    # тайм-ауты, c — только с сайта
    upgrade_timeout: int | None = None
    reboot_timeout: int | None = None
    # какие этапы выполнять
    steps: dict = field(default_factory=lambda: dict.fromkeys(STEP_ORDER, True))
    # куда класть снимки и журналы
    log_root: str = ""
    archive_days: int = 0              # 0 — не заменять старые journal.log архивами ZIP
    # Локальная выборочная проверка ночной камеры во флешере
    thermal_repeat_enabled: bool = True
    thermal_repeat_every: int = 1
    thermal_repeat_minutes: int = 5
    # проверка снимков зума и тепловизора оператором / обученной моделью:
    #   ask  — всегда спрашивать оператора (модель только подсказывает)
    #   auto — модель решает сама, когда обучена и уверена; иначе спрашивает оператора
    #   off  — не спрашивать (только автоматические правила, как раньше)
    review_mode: str = "auto"
    net_enabled: bool = True            # вторая модель — нейросеть (тепловизор и зум дневной камеры; «сама» — если согласны обе)
    sounds: bool = True                # звуковые сигналы: камера подключена / готово / ошибка / оцените снимки
    dataset_root: str = ""              # набор размеченных снимков и модели (пусто — в папке данных)
    # общее обучение через сервер: копии выкладывают примеры, тренер обучает и выкладывает модель
    # тепловизор: если по сети прошивка сорвалась — прошить по кабелю USB Type-C (ждём подключения)
    thermal_usb_fallback: bool | None = None
    thermal_usb_wait: int | None = None        # сколько ждать, пока оператор подключит Type-C, c
    sync_enabled: bool = True
    sync_via_site: bool = True          # ключ станции УТИ; SFTP и общая папка — по выбору
    sync_host: str = ""   # SSH-серверы через запятую (или путь к общей папке)
    sync_port: int = 22
    sync_user: str = ""                 # отдельный пользователь сервера только для обучения (не orangepi: у него sudo)
    sync_password: str = ""             # пароль SSH — вводится в настройках (по умолчанию пусто)
    sync_dir: str = "camera_flasher_training"   # папка в домашней папке пользователя на сервере
    sync_trainer_pc: str = ""           # имя компьютера-тренера (COMPUTERNAME); остальные — получают модель
    sync_interval: int = 600            # как часто обмениваться, c
    synthetic_on: bool = True           # тренер добавляет искусственные примеры брака (кнопка «Убрать» — выкл.)
    # сайт учёта: после прошивки камера записывается в «Ночная камера в сборе с дневной»,
    # считыватель — в «Кронштейн с камерой». Тест — локальный сервер, работа — боевой (меняется адрес)
    site_enabled: bool = True
    site_url: str = "https://station.example.invalid"
    site_key: str = ""                  # ключ станции: сайт → «Станции» (у каждого рабочего места свой)
    profile_from_site: bool = True      # прошивки, конфигурация и параметры — с сайта («Профиль камер»), без связи — копия
    site_operator: str = ""             # последний вошедший оператор (подставляется при входе; ПИН не хранится)
    # одна программа: какое окно открывать при запуске — "flasher" (прошивка) или "reader" (считыватель)
    start_mode: str = "flasher"
    # считыватель: снимки «Проверить камеру» + оценка ИИ — на сервер обучения (папка checks)
    checks_upload: bool = True

    def missing_params(self):
        """Параметры прошивки, которых нет (профиль с сайта не получен или на сайте не заполнены)."""
        return [PROFILE_TITLES[k] for k in PROFILE_PARAMS if getattr(self, k, None) is None]

    def cam_ip(self):
        """Адрес, по которому подключаться к камере в начале: радио → заводской, кабель → новый."""
        return self.new_ip if self.connection == "cable" else self.old_ip

    def ip_order(self, after_ip=False):
        """Порядок адресов для поиска камеры. after_ip — этап смены IP уже пройден (камера на новом).
        Иначе порядок задаёт выбранный канал (радио — сначала заводской, кабель — сначала новый)."""
        cable_first = [a for a in (self.new_ip, self.old_ip) if a]
        if after_ip or self.connection == "cable":
            return cable_first
        return cable_first[::-1]

    def missing_passwords(self):
        """Какие пароли камеры не заданы (названия полей окна настроек). Пусто — все заданы."""
        names = (("factory_password", "заводской пароль admin"), ("password", "новый пароль admin"),
                 ("root_password", "пароль root"))
        return [title for key, title in names if not getattr(self, key)]

    def enabled_steps(self):
        return [s for s in STEP_ORDER if self.steps.get(s, True)]

    def logs_dir(self):
        return self.log_root or os.path.join(data_dir(), "logs")

    def dataset_dir(self):
        return self.dataset_root or os.path.join(data_dir(), "dataset")

    # ---- файл ----
    @staticmethod
    def path():
        return os.path.join(data_dir(), "settings.json")

    @staticmethod
    def _old_settings_files():
        """Настройки прежних установок флешера камер: отдельный CameraFlasher (%LOCALAPPDATA%, Документы)
        и папки программ рядом с этой (…\\CameraFlasher\\data, …\\UTIFlasher_<версия>\\data)."""
        import glob
        out = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "CameraFlasher", "settings.json"),
               os.path.join(os.path.expanduser("~"), "Documents", "CameraFlasher", "settings.json")]
        parent = os.path.dirname(app_dir())
        out += glob.glob(os.path.join(parent, "*", "data", "settings.json"))
        out += glob.glob(os.path.join(parent, "*", "settings.json"))
        return out

    def _inherit_sync_password(self, path):
        """Пароль SSH сервера обучения пуст (так было после перехода во флешер УТИ 2026-11-25: настройки
        создались заново — обмен и очередь проверок не работали) — взять из прежней установки, если там
        тот же сервер. Пароль зашифрован DPAPI под этого пользователя Windows. True — найден."""
        here = os.path.normcase(os.path.abspath(path))
        for p in self._old_settings_files():
            if not p or os.path.normcase(os.path.abspath(p)) == here or not os.path.isfile(p):
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    old = json.load(f)
                pwd, _ = secrets.unprotect(old.get("sync_password", ""))
            except Exception:                                       # noqa: BLE001 — чужой/битый файл
                continue
            if pwd and (old.get("sync_host") or "").strip() == (self.sync_host or "").strip() \
                    and (old.get("sync_user") or "").strip() == (self.sync_user or "").strip():
                self.sync_password = pwd
                return True
        return False

    @classmethod
    def load(cls, path=None):
        default_path = path is None
        if path is None:
            path = cls.path()
            old = os.path.join(app_dir(), "settings.json")      # перенос со старого места (рядом с exe)
            if not os.path.exists(path) and os.path.exists(old):
                try:
                    import shutil
                    shutil.copy2(old, path)
                except OSError:
                    path = old
        s = cls()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return s
        known = {f.name for f in fields(cls)}
        plain = False
        for k, v in data.items():
            if k in PROFILE_PARAMS:               # старый файл: параметры прошивки — только с сайта
                continue
            if k in known:
                if k in SECRET_FIELDS:
                    v, was_plain = secrets.unprotect(v)
                    plain = plain or (was_plain and bool(v))
                setattr(s, k, v)
        if type(s.archive_days) is not int or not 0 <= s.archive_days <= 3650:
            s.archive_days = 0
        if type(s.thermal_repeat_enabled) is not bool:
            s.thermal_repeat_enabled = cls.thermal_repeat_enabled
        for key, limit in (("thermal_repeat_every", 999), ("thermal_repeat_minutes", 15)):
            value = getattr(s, key)
            setattr(s, key, min(limit, max(1, value)) if type(value) is int else getattr(cls, key))
        for st in STEP_ORDER:                     # новые этапы — включены по умолчанию
            s.steps.setdefault(st, True)
        if s.site_url.lower().startswith("http://"):   # сайт учёта — только https
            s.site_url = cls.site_url
        if default_path and not s.sync_password and s._inherit_sync_password(path):
            plain = True                          # сохранить сразу (зашифрованным)
        if plain and secrets.available():         # старый файл с открытыми паролями — пересохранить зашифрованным
            try:
                s.save(path)
            except (OSError, ValueError):
                pass
        return s

    def save(self, path=None):
        if self.site_url.lower().startswith("http://"):
            raise ValueError("Адрес сайта учёта: только https (http:// не сохраняется)")
        path = path or self.path()
        tmp = path + ".tmp"
        data = asdict(self)
        data.update(self.__dict__.get("_profile_local", {}))   # поля, заданные сайтом, — сохраняются локальные
        for k in PROFILE_PARAMS:                  # параметры прошивки в файл не пишутся (и убираются из старого)
            data.pop(k, None)
        for k in SECRET_FIELDS:
            data[k] = secrets.protect(data[k])
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
