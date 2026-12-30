"""Клиент JSON-RPC камеры (/RPC2) — тот же API, которым пользуется её веб-интерфейс."""

import base64
import hashlib
import os
import socket
import threading
import time

import requests
from requests.auth import HTTPDigestAuth

try:                                  # связь через карту стенда, мимо VPN (uti/net.py)
    from uti.net import create_connection, holding, Adapter
except ImportError:                   # раздел запущен отдельно от УТИ Флешера — путь выбирает Windows
    from contextlib import nullcontext
    create_connection, holding, Adapter = socket.create_connection, lambda ip=None: nullcontext(), None

# Коды ошибок входа (из js/core/interfaceLogin.js камеры)
LOGIN_ERRORS = {
    268632070: "нет такого пользователя",
    268632071: "неверный пароль",
    268632073: "IP в чёрном списке",
    268632074: "пользователь уже вошёл",
    268632081: "учётная запись ЗАБЛОКИРОВАНА после неверных попыток — подождите или перезагрузите камеру по питанию",
    268632075: "камера занята / слишком много подключений",
}
LOGIN_CHALLENGE_CODES = (268632079, 401)


WRONG_PASSWORD = 268632071


class CameraError(RuntimeError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code          # код ошибки камеры (например WRONG_PASSWORD), если известен


class Cancelled(Exception):
    """Пользователь нажал «Стоп»."""


def md5u(s):
    return hashlib.md5(s.encode()).hexdigest().upper()


def sha256u(s):
    return hashlib.sha256(s.encode()).hexdigest().upper()


def local_session():
    """HTTP-сессия для камеры БЕЗ системных прокси: иначе requests берёт прокси Windows
    (например, VPN-клиента) и запросы к камере — с хешами паролей и cookie — уходят через него."""
    s = requests.Session()
    s.trust_env = False
    if Adapter:
        s.mount("http://", Adapter())
    return s


_NET = local_session()


def thermal_frame_ready(data: bytes) -> bool:
    return _thermal_quality(data) is not None


def _thermal_quality(data: bytes) -> float | None:
    """При запуске модуля CGI отдаёт однотонный JPEG, иногда с надписями по краям."""
    import cv2
    import numpy as np

    if not data:
        return None
    try:
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    except cv2.error:
        return None
    if frame is None:
        return None
    h, w = frame.shape
    region = frame[h // 6:h - h // 6, w // 6:w - w // 6]
    low, high = np.percentile(region[::3, ::3], (1, 99))
    if high - low <= 3:
        return None
    # При запуске за однотонным кадром бывает «снег». У него почти весь
    # контраст исчезает при усреднении по блокам. Сам снимок не сглаживаем.
    small = cv2.resize(region, (32, 24), interpolation=cv2.INTER_AREA)
    ratio = float(small.std() / max(region.std(), 1e-6))
    return ratio if ratio >= 0.35 else None


# ----------------------------- ожидания с отменой ----------------------------
def sleep(seconds, stop=None):
    """Пауза, которую можно прервать кнопкой «Стоп»."""
    if stop is None:
        time.sleep(seconds)
        return
    if stop.wait(seconds):
        raise Cancelled()


def check(stop):
    if stop is not None and stop.is_set():
        raise Cancelled()


def is_online(ip):
    try:
        return _NET.get(f"http://{ip}/", timeout=2).status_code == 200
    except requests.RequestException:
        return False


def port_open(ip, timeout=0.8):
    """Отвечает ли устройство — быстро, для индикатора связи в окне. Мало, что TCP 80 принял
    соединение: VPN (Happ, туннель 192.0.2.10) «принимает» подключение к любому адресу, даже
    несуществующему. Поэтому ждём начало HTTP-ответа. ip может быть «host:port» (эмулятор)."""
    host, _, port = ip.partition(":")
    try:
        with create_connection((host, int(port or 80)), timeout=timeout) as sock:
            sock.settimeout(timeout)
            # HEAD камера молча закрывает — нужен GET
            sock.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
            return sock.recv(16).startswith(b"HTTP/")
    except (OSError, ValueError):
        return False


def login_ready(ip, user="admin", *, confirm_device=False):
    """Готов ли вход: первый шаг global.login (без пароля) отдаёт «вызов» realm/random.
    Это НЕ попытка входа — пароль не передаётся, счётчик неверных попыток не растёт."""
    try:
        r = _NET.post(f"http://{ip}/RPC2_Login", timeout=1 if confirm_device else 3,
                      allow_redirects=not confirm_device, json={
            "method": "global.login", "id": 1,
            "params": {"userName": user, "password": "", "clientType": "Web3.0", "loginType": "Direct"}})
        data = r.json()
        error = data.get("error") if isinstance(data, dict) else None
        if not isinstance(error, dict) or error.get("code") not in LOGIN_CHALLENGE_CODES:
            return False
        if not confirm_device:
            return True
        params = data.get("params")
        return isinstance(params, dict) and bool(params.get("realm") and params.get("random"))
    except (requests.RequestException, ValueError):
        return False


def camera_present(ip, user="admin"):
    """Индикатор: веб-страница VPN или другого устройства не подтверждает наличие камеры."""
    return login_ready(ip, user, confirm_device=True)


def serial_from_realm(ip, user="admin"):
    """Серийный номер без пароля: «вызов» входа отдаёт realm «Login to <номер>».
    Как login_ready — не попытка входа, счётчик неверных попыток не растёт. None — не удалось."""
    try:
        r = _NET.post(f"http://{ip}/RPC2_Login", timeout=3, json={
            "method": "global.login", "id": 1,
            "params": {"userName": user, "password": "", "clientType": "Web3.0", "loginType": "Direct"}})
        realm = str((r.json().get("params") or {}).get("realm") or "")
    except (requests.RequestException, ValueError):
        return None
    return realm[len("Login to "):].strip() or None if realm.startswith("Login to ") else None


def wait_until(cond, timeout, stop=None, interval=1.0):
    """Ждёт cond() до timeout c (None — бесконечно). True — дождались."""
    end = None if timeout is None else time.time() + timeout
    while True:
        check(stop)
        if cond():
            return True
        if end is not None and time.time() >= end:
            return False
        sleep(interval, stop)


def wait_online(ips, timeout, stop=None):
    """Ждёт, пока ответит любой из адресов. Возвращает адрес или None."""
    ips = [ips] if isinstance(ips, str) else list(ips)
    end = None if timeout is None else time.time() + timeout
    while True:
        check(stop)
        for ip in ips:
            if is_online(ip):
                return ip
        if end is not None and time.time() >= end:
            return None
        sleep(2, stop)


def wait_offline(ip, timeout, stop=None):
    return wait_until(lambda: not is_online(ip), timeout, stop, 2)


def wait_login_ready(ip, timeout=60, stop=None):
    return wait_until(lambda: login_ready(ip), timeout, stop, 1)


# ----------------------------- клиент ---------------------------------------
class Camera:
    def __init__(self, ip):
        self.ip = ip
        self.base = f"http://{ip}"
        self.http = local_session()
        self.session = None
        self.realm = None
        self.encryption = "Default"
        self.user = None
        self.password = None
        self._snapshot_auth = None
        self.snapshot_stop = None
        self._id = 0
        self._lock = threading.Lock()

    # --- транспорт ---
    def _post(self, path, payload, timeout=15):
        with self._lock:
            self._id += 1
            payload = dict(payload, id=self._id)
        if self.session is not None:
            payload.setdefault("session", self.session)
        r = self.http.post(self.base + path, json=payload, timeout=timeout, allow_redirects=False)
        if 300 <= r.status_code < 400:
            raise CameraError(f"Камера вернула перенаправление HTTP {r.status_code}")
        r.raise_for_status()
        return r.json()

    def call(self, method, params=None, obj=None, timeout=15):
        payload = {"method": method, "params": params}
        if obj is not None:
            payload["object"] = obj
        resp = self._post("/RPC2", payload, timeout)
        if not resp.get("result"):
            err = resp.get("error") or {}
            raise CameraError(f"{method}: ошибка {err.get('code')} {err.get('message', '')}".strip())
        return resp.get("params")

    def call_ok(self, method, params=None, obj=None):
        try:
            return True, self.call(method, params, obj)
        except (CameraError, requests.RequestException) as e:
            return False, str(e)

    # --- вход ---
    def hash_password(self, user, password, realm=None):
        realm = realm or self.realm
        if self.encryption == "DigestSHA256":
            return sha256u(f"{user}:{realm}:{password}")
        if self.encryption == "Plain":
            return password
        return md5u(f"{user}:{realm}:{password}")

    def login(self, user, password):
        """Ровно одна попытка входа (без подбора)."""
        self.session = None
        first = self._post("/RPC2_Login", {"method": "global.login", "params": {
            "userName": user, "password": "", "clientType": "Web3.0", "loginType": "Direct"}})
        self.session = first.get("session")
        p = first.get("params") or {}
        code = (first.get("error") or {}).get("code")
        if code not in LOGIN_CHALLENGE_CODES:
            raise CameraError("Вход: неожиданный ответ камеры")
        self.realm, random_ = p.get("realm"), p.get("random")
        self.encryption = p.get("encryption", "Default")

        if self.encryption in ("Basic", "Plain") and os.getenv("UTI_CAMERA_REQUIRE_DIGEST") == "1":
            raise CameraError("Камера не поддерживает обязательный вход Digest")
        if self.encryption == "Basic":
            auth = base64.b64encode(f"{user}:{password}".encode()).decode()
        elif self.encryption == "DigestSHA256":
            auth = sha256u(f"{user}:{random_}:{sha256u(f'{user}:{self.realm}:{password}')}")
        elif self.encryption == "Default":
            auth = md5u(f"{user}:{random_}:{md5u(f'{user}:{self.realm}:{password}')}")
        elif self.encryption == "Plain":
            auth = password
        else:
            raise CameraError("Камера запросила неизвестный способ входа")

        second = self._post("/RPC2_Login", {"method": "global.login", "params": {
            "userName": user, "password": auth, "clientType": "Web3.0",
            "loginType": "Direct", "authorityType": self.encryption}})
        if not second.get("result"):
            err = second.get("error") or {}
            perr = (second.get("params") or {}).get("error")
            code = err.get("code")
            if perr == "PasswordNotValid":
                code = 268632071
            elif perr == "HasBeenLocked":
                code = 268632081
            reason = LOGIN_ERRORS.get(code, "камера отклонила запрос")
            raise CameraError(f"Вход не удался: {reason}", code)
        self.session = second.get("session", self.session)
        self.user, self.password = user, password
        self._snapshot_auth = HTTPDigestAuth(user, password)
        for name in ("VSWebClientSessionID", "DhWebClientSessionID", "WebClientSessionID"):
            self.http.cookies.set(name, str(self.session))
        self.http.cookies.set("username", user)
        return True

    def keep_alive(self):
        self.call_ok("global.keepAlive", {"timeout": 300, "active": True})

    def logout(self):
        if self.session is not None:
            self.call_ok("global.logout")
            self.session = None

    # --- удобные методы ---
    def get_config(self, name):
        return self.call("configManager.getConfig", {"name": name})["table"]

    def set_config(self, name, table):
        return self.call("configManager.setConfig", {"name": name, "table": table, "options": []})

    def serial(self):
        return self.call("magicBox.getSerialNo")["sn"]

    def firmware_version(self):
        return (self.call("magicBox.getSoftwareVersion").get("version") or {})

    def thermal_module(self):
        """Модуль тепловизора: {"version", "model", "serial", "state"}; камера его не отдаёт — {}.
        Только чтение, без режима прошивки (проверено 2026-12-07 на DEMO-CAMERA-001: V1.00.0.R.20260703)."""
        ok, res = self.call_ok("magicBox.getSubModules")
        rows = res.get("subModules") if ok and isinstance(res, dict) else None
        if isinstance(rows, dict):
            rows = [rows]
        m = next((r for r in rows or [] if isinstance(r, dict)
                  and str(r.get("ModuleName")).strip().casefold() == "thermal"), None)
        if m is None:
            return {}
        return {k: str(m.get(n) or "").strip(" \r\n\t\x00") for k, n in
                (("version", "SoftwareVersion"), ("model", "ModuleType"), ("serial", "SerialNo"), ("state", "State"))}

    def upload(self, path, field, file_path, timeout=900):
        """Загрузка файла как HTML-форма веб-интерфейса: чистый путь (с ?query камера отвечает 404),
        сессия — в cookie VSWebClientSessionID."""
        self.keep_alive()
        headers = {"Referer": f"{self.base}/", "Origin": self.base}
        with open(file_path, "rb") as f:
            files = {field: (os.path.basename(file_path), f, "application/octet-stream")}
            r = self.http.post(self.base + path, files=files, headers=headers, timeout=timeout,
                               allow_redirects=False)
        if r.status_code != 200:
            raise CameraError(f"Загрузка {path}: HTTP {r.status_code}")
        return r.text

    def instance(self, factory_method, channel=0):
        """xxx.factory.instance: id объекта камера возвращает в поле result (не в params)."""
        resp = self._post("/RPC2", {"method": factory_method, "params": {"channel": channel}})
        obj = resp.get("result")
        if not obj or obj is True:
            raise CameraError(f"{factory_method}: камера не дала объект ({resp.get('error')})")
        return obj

    def ptz_object(self, channel=0):
        return self.instance("ptz.factory.instance", channel)

    def video_input_object(self, channel=0):
        return self.instance("devVideoInput.factory.instance", channel)

    def _snapshot_bytes(self, channel, timeout):
        if self._snapshot_auth is None:
            self._snapshot_auth = HTTPDigestAuth(self.user, self.password)
        try:
            r = self.http.get(f"{self.base}/cgi-bin/snapshot.cgi?channel={channel}",
                              auth=self._snapshot_auth, timeout=timeout, allow_redirects=False)
        except requests.RequestException:
            return None
        if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image"):
            return r.content
        return None

    def snapshot(self, save_to, channel=1):
        """Для ночника сохраняем исходный JPEG с типичной для серии долей крупного контраста."""
        data = self._snapshot_bytes(channel, 15)
        if not data:
            return False
        if channel == 2:
            score = _thermal_quality(data)
            if score is None:
                return False
            frames = [(score, data)]
            for _ in range(2):
                sleep(0.2, self.snapshot_stop)
                candidate = self._snapshot_bytes(channel, 3)
                score = _thermal_quality(candidate)
                if score is not None:
                    frames.append((score, candidate))
            check(self.snapshot_stop)
            if len(frames) < 2:
                return False
            frames.sort(key=lambda item: item[0])
            data = frames[1][1]
        with open(save_to, "wb") as f:
            f.write(data)
        return True
