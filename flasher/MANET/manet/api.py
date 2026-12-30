"""HTTP API модуля связи (реверс web UI и программ RF Measurement / RF Power Calibration).

Порт 80:  GET/POST /config, /configadvanced, /deviceinfo (POST — калибровка мощности), GET /status, /version
Порт 8080: POST /upload (multipart, поле "file") -> "OK", затем GET /licenceupdate (или /update) -> "OK"
Авторизации у API нет. Поиск: UDP-широковещание на порт 7000.
"""

import ast
import json
import os
import random
import select
import socket
import time

import requests

try:                                  # связь через карту стенда, мимо VPN (uti/net.py)
    from uti.net import create_connection, holding, Adapter
except ImportError:                   # раздел запущен отдельно от УТИ Флешера — путь выбирает Windows
    from contextlib import nullcontext
    create_connection, holding, Adapter = socket.create_connection, lambda ip=None: nullcontext(), None


HTTP_PORT = None       # для тестов (эмулятор); у модуля — 80 / 8080
UPLOAD_PORT = 8080
SOURCES = {}           # адрес модуля → адрес сетевой карты ПК, через которую он отвечает (netscan.py); нет — путь Windows


class _From(requests.adapters.HTTPAdapter):
    """Запросы с заданного адреса ПК: у ПК две карты в одной подсети, модуль — на той, что Windows не выбирает."""

    def __init__(self, source):
        self._source = source
        super().__init__()

    def init_poolmanager(self, *a, **k):
        k["source_address"] = (self._source, 0)
        super().init_poolmanager(*a, **k)


def browser_multipart(field, filename, data):
    """multipart/form-data как у Chrome: (тело, Content-Type)."""
    b = "----WebKitFormBoundary" + "".join(random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
                                           for _ in range(16))
    head = (f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
    return head + data + f"\r\n--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


class NodeError(RuntimeError):
    pass


class Node:
    def __init__(self, ip, timeout=5, source=None):
        """source — адрес карты ПК; None — как запомнил поиск (SOURCES), "" — путь выбирает Windows."""
        self.ip = ip
        self.timeout = timeout
        self.s = requests.Session()
        self.s.trust_env = False          # системный прокси / VPN не должен перехватывать запросы к модулю
        self.source = SOURCES.get(ip) if source is None else source
        if self.source:
            self.s.mount("http://", _From(self.source))
        elif source is None and Adapter:
            self.s.mount("http://", Adapter())

    # ---- базовое ----
    def url(self, path, port=None):
        port = port or HTTP_PORT
        return f"http://{self.ip}{':' + str(port) if port else ''}/{path.lstrip('/')}"

    def get(self, path, timeout=None):
        try:
            r = self.s.get(self.url(path), timeout=timeout or self.timeout)
        except requests.RequestException as e:
            raise NodeError(f"{self.ip}: нет ответа на {path} ({e.__class__.__name__})") from None
        if r.status_code != 200:
            raise NodeError(f"{self.ip}: {path} -> HTTP {r.status_code}")
        return r.text

    def get_json(self, path, timeout=None):
        text = self.get(path, timeout)
        try:
            return json.loads(text)
        except ValueError:
            raise NodeError(f"{self.ip}: {path} вернул не JSON") from None

    def post_json(self, path, data, timeout=None):
        """POST как веб-интерфейс (axios): тело — JSON-строка, Content-Type: text/plain.
        С application/json импорт .msconf модуль обрывал (ConnectionError), так же — проходит (2026-11-19)."""
        try:
            r = self.s.post(self.url(path), data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                            headers={"Content-Type": "text/plain", "Accept": "application/json, text/plain, */*"},
                            timeout=timeout or self.timeout)
        except requests.RequestException as e:
            raise NodeError(f"{self.ip}: нет ответа на POST {path} ({e.__class__.__name__})") from None
        if r.status_code != 200:
            raise NodeError(f"{self.ip}: POST {path} -> HTTP {r.status_code}")
        return r.text

    # ---- чтение ----
    def version(self, timeout=None):
        return self.get("version", timeout).split("<br")[0].strip()

    def config(self):
        return self.get_json("config")

    def config_advanced(self):
        return self.get_json("configadvanced")

    def device_info(self):
        return self.get_json("deviceinfo", timeout=10)

    def status(self):
        return self.get_json("status")

    def alive(self, timeout: float = 2.0):
        try:
            return bool(self.version(timeout))
        except NodeError:
            return False

    # ---- запись ----
    def set_config(self, data):
        return self.post_json("config", data)

    def set_config_advanced(self, data):
        return self.post_json("configadvanced", data)

    def set_device_info(self, data):
        """Калибровка мощности (как RF Power Calibration)."""
        return self.post_json("deviceinfo", data)

    def upload_port_open(self, timeout=3.0):
        """Служба загрузки файлов (порт 8080). 2026-11-20: после установки лицензии она бывает выключена
        до перезагрузки модуля — тогда загрузка сразу падает с ConnectionError."""
        port = UPLOAD_PORT if HTTP_PORT is None else UPLOAD_PORT
        try:
            if self.source:
                s = socket.create_connection((self.ip, port), timeout, (self.source, 0))
            else:
                s = create_connection((self.ip, port), timeout)
            s.close()
            return True
        except OSError:
            return False

    def upload(self, path, field="file", timeout=600):
        """Загрузка файла РОВНО как браузер (Chrome): граница ----WebKitFormBoundary…, у части файла
        Content-Type: application/octet-stream. С multipart от requests модуль отвечает «OK», но файл
        разбирает неверно — /licenceupdate потом даёт 400 "INVALID_MSG_FORMAT" (проверено 2026-11-19)."""
        with open(path, "rb") as f:
            data = f.read()
        body, ctype = browser_multipart(field, os.path.basename(path), data)
        try:
            r = self.s.post(self.url("upload", UPLOAD_PORT), data=body, timeout=timeout,
                            headers={"Content-Type": ctype, "Accept": "application/json, text/plain, */*"})
        except requests.RequestException as e:
            raise NodeError(f"{self.ip}: загрузка файла не удалась ({e.__class__.__name__})") from None
        if r.status_code != 200 or r.text.strip().strip('"') != "OK":
            raise NodeError(f"{self.ip}: загрузка файла: HTTP {r.status_code}")

    def apply_license(self):
        try:
            r = self.s.get(self.url("licenceupdate"), timeout=60)
        except requests.RequestException as e:
            raise NodeError(f"{self.ip}: нет ответа на licenceupdate ({e.__class__.__name__})") from None
        text = r.text.strip().strip('"')
        if r.status_code != 200 or text != "OK":
            reason = "INVALID_MSG_FORMAT" if text == "INVALID_MSG_FORMAT" else f"HTTP {r.status_code}"
            raise NodeError(f"{self.ip}: модуль не принял лицензию: {reason}")

    def reboot(self):
        """Перезагрузка: GET /reset -> "OK", модуль уходит в перезагрузку (~25 c), настройки сохраняются
        (проверено 2026-11-19 на node51). /reboot и /restart не отвечают — не использовать."""
        try:
            r = self.s.get(self.url("reset"), timeout=10)
        except requests.RequestException as e:
            raise NodeError(f"{self.ip}: нет ответа на reset ({e.__class__.__name__})") from None
        if r.status_code != 200 or r.text.strip().strip('"') not in ("OK", "REBOOTING"):
            raise NodeError(f"{self.ip}: reset -> HTTP {r.status_code}")
        self.wait_down(40)

    # ---- ожидание ----
    def wait_down(self, timeout=30):
        t = time.time()
        while time.time() - t < timeout:
            if not self.alive(1.5):
                return True
            time.sleep(1)
        return False

    def wait_up(self, timeout=180, stop=None):
        t = time.time()
        while time.time() - t < timeout:
            if stop and stop():
                raise NodeError("остановлено")
            if self.alive(2):
                return time.time() - t
            time.sleep(2)
        raise NodeError(f"{self.ip}: модуль не появился за {timeout} c")


def license_info(devinfo):
    """licenseinfo приходит строкой с python-словарём (одинарные кавычки)."""
    li = devinfo.get("licenseinfo")
    if isinstance(li, str):
        try:
            li = ast.literal_eval(li)
        except (ValueError, SyntaxError):
            try:
                li = json.loads(li)
            except ValueError:
                li = None
    return li if isinstance(li, dict) else {}


STOCK_MAX_NODES = 2     # заводская (стоковая) лицензия: 2 узла, 1 хоп — возможности урезаны


def is_stock(devinfo, stock_max_nodes=STOCK_MAX_NODES):
    li = license_info(devinfo)
    return not li or (li.get("maxNodeNum") or 0) <= stock_max_nodes


def licensed(devinfo, stock_max_nodes=STOCK_MAX_NODES):
    """Стоит НАША лицензия: S/N в списке и это не стоковая (узлов больше stock_max_nodes)."""
    li = license_info(devinfo)
    return devinfo.get("deviceSn") in (li.get("deviceList") or []) and not is_stock(devinfo, stock_max_nodes)


def discover(timeout=2.0, local_ips=None):
    """UDP-поиск модулей (как лупа в RF-программах). Ответ: {"device":"mesh","ipAddr":...}."""
    msg = b'{"class":"device", "type":"discover", "info":{"deviceName":"mesh"}}'
    socks = []
    for ip in local_ips or local_ipv4():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind((ip, 0))
            s.sendto(msg, ("255.255.255.255", 7000))
            socks.append(s)
        except OSError:
            pass
    found = []
    end = time.time() + timeout
    while socks and time.time() < end:
        for s in select.select(socks, [], [], max(0.05, end - time.time()))[0]:
            try:
                js = json.loads(s.recvfrom(4096)[0].decode("utf-8", "replace").strip())
                if js.get("device") == "mesh" and js.get("ipAddr", "").strip() not in found:
                    found.append(js["ipAddr"].strip())
            except (OSError, ValueError):
                pass
    for s in socks:
        s.close()
    return found


def local_ipv4():
    try:
        return [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        return []
