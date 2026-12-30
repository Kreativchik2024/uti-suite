"""Что видно в браузере, пока роутер настраивается: скрытый Edge или Chrome открывает веб-интерфейс роутера (LuCI),
сюда приходят картинка страницы и её ошибки (коды ответа, обрывы, ошибки скриптов, всплывающие окна).

Браузер — уже установленный в Windows, управление по DevTools. Одноразовый профиль в доступной папке данных раздела,
выход в сеть только через Proxy ниже: он пускает лишь к адресам роутера и подключается через карту стенда, мимо VPN.
В ограниченном Windows Job создание процесса страницы может быть запрещено.
На ход настройки не влияет: не открылся браузер — роутеры настраиваются как раньше.
Модуль без Qt: окно — browser.py.
"""

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime

from . import core

BROWSERS = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
SIZE = (1280, 800)
KEEP_FRAMES = 20             # последних разных кадров — в папку снимков при ошибке
KEEP_SHOTS = 60              # папок со снимками ошибок на диске


class BrowserError(RuntimeError):
    pass


def find_browser():
    for rel in BROWSERS:
        for base in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            path = os.path.join(os.environ.get(base) or "", rel)
            if os.path.isabs(path) and os.path.isfile(path):
                return path
    return None


class BrowserTimeout(BrowserError):
    """Страница не ответила вовремя (переход, роутер завис): кадр пропускаем, браузер жив."""


class Proxy:
    """HTTP-прокси на 127.0.0.1 только для адресов allowed. Соединения — как у всего раздела (карта стенда, мимо VPN)."""

    def __init__(self, allowed, connect=None):
        self.allowed = set(allowed)
        self.connect = connect or core.create_connection
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def close(self):
        self.sock.close()

    def _serve(self):
        while True:
            try:
                c, _a = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _one(self, c):
        up = None
        try:
            c.settimeout(20)
            head = b""
            while b"\r\n\r\n" not in head:
                part = c.recv(65536)
                if not part or len(head) > 1 << 18:
                    return
                head += part
            head, body = head.split(b"\r\n\r\n", 1)
            lines = head.split(b"\r\n")
            method, url, ver = lines[0].decode("latin-1").split(" ", 2)
            m = re.match(r"(?:(https?)://)?([^/:]+)(?::(\d+))?(/.*)?$", url)
            if not m or m.group(2) not in self.allowed:
                c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            port = int(m.group(3) or (443 if method == "CONNECT" else 80))
            try:
                up = self.connect((m.group(2), port), timeout=5)
            except OSError:
                c.sendall(b"HTTP/1.1 504 Gateway Timeout\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            if method == "CONNECT":
                c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                up.sendall(body)
            else:
                keep = [x for x in lines[1:] if x.split(b":", 1)[0].lower() not in (b"proxy-connection", b"connection")]
                up.sendall(b"\r\n".join([f"{method} {m.group(4) or '/'} {ver}".encode("latin-1"), *keep,
                                         b"Connection: close"]) + b"\r\n\r\n" + body)
            for s in (c, up):
                s.settimeout(60)
            t = threading.Thread(target=self._pipe, args=(c, up), daemon=True)
            t.start()
            self._pipe(up, c)
        except (OSError, ValueError):
            pass
        finally:
            for s in (c, up):
                if s is not None:
                    s.close()

    @staticmethod
    def _pipe(src, dst):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def _tie_to_us(proc):
    """Браузер закрывается вместе с программой, даже если её сняли принудительно (Job Object Windows)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k.CreateJobObjectW(None, None)
    info = (ctypes.c_ubyte * (144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112))()
    info[16] = 0x00                                        # LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000)
    info[17] = 0x20
    k.SetInformationJobObject(job, 9, info, len(info))
    k.AssignProcessToJobObject(job, int(proc._handle))
    return job


class Page:
    """Страница скрытого браузера: команды и события DevTools."""

    def __init__(self, proxy_port, exe=None):
        exe = exe or find_browser()
        if not exe:
            raise BrowserError("не найден Edge или Chrome")
        self.dir = tempfile.mkdtemp(prefix="uti_router_browser_", dir=core.data_dir())
        self.proc = self.ws = None
        self.n, self.events = 0, []
        try:
            self._start(exe, proxy_port)
        except BrowserError:
            self.close()
            raise
        except Exception as e:                              # noqa: BLE001 — антивирус, нет прав, другой ответ браузера
            self.close()
            raise BrowserError(f"браузер не запустился: {e}") from None

    def _start(self, exe, proxy_port):
        import websocket
        self.proc = subprocess.Popen(
            [exe, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir}",
             f"--proxy-server=http://127.0.0.1:{proxy_port}", "--proxy-bypass-list=<-loopback>",
             f"--window-size={SIZE[0]},{SIZE[1]}", "--disable-gpu", "--no-first-run",
             "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-background-networking",
             "--disable-component-update",
             "--ignore-certificate-errors", "--lang=ru", "about:blank"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.job = _tie_to_us(self.proc)
        port_file, end = os.path.join(self.dir, "DevToolsActivePort"), time.time() + 40
        port = None
        while port is None:
            if self.proc.poll() is not None:
                raise BrowserError("браузер сразу закрылся (возможно, его запуск запрещает антивирус)")
            if time.time() > end:
                raise BrowserError("DevToolsActivePort не появился за 40 с")
            try:
                with open(port_file, encoding="ascii") as f:
                    port = int(f.readline())
            except (OSError, ValueError):
                time.sleep(0.1)
        web = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url, last_error = None, None
        while not url:
            if self.proc.poll() is not None:
                raise BrowserError("браузер закрылся при подключении к DevTools HTTP")
            try:
                with web.open(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                    url = next((t["webSocketDebuggerUrl"] for t in json.load(r) if t.get("type") == "page"), None)
            except (OSError, ValueError) as e:
                last_error = e
            if not url:
                if time.time() > end:
                    raise BrowserError(f"DevTools HTTP не ответил за 40 с: {last_error or 'страница не появилась'}")
                time.sleep(0.2)
        while self.ws is None:
            if self.proc.poll() is not None:
                raise BrowserError("браузер закрылся при подключении к DevTools WebSocket")
            try:
                self.ws = websocket.create_connection(url, timeout=3, suppress_origin=True,
                                                      http_no_proxy=["127.0.0.1"])
            except (OSError, websocket.WebSocketException) as e:
                if time.time() > end:
                    raise BrowserError(f"DevTools WebSocket не ответил за 40 с: {e}") from None
                time.sleep(0.2)
        for d in ("Page", "Runtime", "Network", "Log"):
            self.call(f"{d}.enable")
        self.call("Network.setCacheDisabled", cacheDisabled=True)
        self.call("Emulation.setDeviceMetricsOverride", width=SIZE[0], height=SIZE[1], deviceScaleFactor=1, mobile=False)

    def call(self, method, timeout=10, **params):
        """Команда и её ответ. События, пришедшие до ответа, копятся в self.events."""
        self.n += 1
        mine, end = self.n, time.time() + timeout
        self.ws.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            m = self._recv(end - time.time())
            if m is None:
                raise BrowserTimeout(f"браузер не ответил ({method})")
            if m.get("id") == mine:
                if "error" in m:
                    raise BrowserError(m["error"].get("message", method))
                return m.get("result") or {}

    def _recv(self, wait):
        """Одно сообщение за wait секунд; событие — в self.events. None — не пришло."""
        import websocket
        if wait <= 0:
            return None
        self.ws.settimeout(wait)
        try:
            m = json.loads(self.ws.recv() or "{}")
        except websocket.WebSocketTimeoutException:
            return None
        except (OSError, ValueError, websocket.WebSocketException) as e:
            raise BrowserError(f"браузер закрылся ({type(e).__name__})") from None
        if m.get("method") == "Page.javascriptDialogOpening":   # окно на странице: ответить сразу, иначе страница стоит
            self.n += 1
            self.ws.send(json.dumps({"id": self.n, "method": "Page.handleJavaScriptDialog", "params": {"accept": True}}))
        if m.get("method"):
            self.events.append(m)
        return m

    def pump(self, sec):
        """Принимать события sec секунд; вернуть накопленные."""
        end = time.time() + sec
        while self._recv(end - time.time()) is not None:
            pass
        out, self.events = self.events, []
        return out

    def close(self):
        if self.ws is not None:
            try:
                self.ws.close(timeout=1)
            except Exception:                               # noqa: BLE001
                pass
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if getattr(self, "job", None):
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.job))
        for _ in range(10):
            shutil.rmtree(self.dir, ignore_errors=True)
            if not os.path.exists(self.dir):
                break
            time.sleep(0.2)


# вход в LuCI: поле пароля есть — заполнить и отправить форму; «in» — уже внутри, «wait» — страница ещё не готова
LOGIN_JS = """(function (target, p) {
  if (location.hostname !== target || !['http:', 'https:'].includes(location.protocol)) return 'wait';
  var f = document.querySelector('input[name=luci_password]');
  if (!f) return document.readyState === 'complete' && document.body && document.body.innerText.trim() ? 'in' : 'wait';
  if (p === null) return 'form';
  if (!f.form || f.form.method !== 'post' || new URL(f.form.action).origin !== location.origin) return 'blocked';
  var u = document.querySelector('input[name=luci_username]');
  if (u) u.value = 'root';
  f.value = p;
  f.form.submit();
  return 'sent';
})(%s, %s)"""


def page_error(ev, requests):
    """Событие DevTools → текст ошибки или None. requests — {requestId: адрес} (для обрывов)."""
    m, p = ev["method"], ev.get("params") or {}
    short = lambda u: re.sub(r"^https?://[^/]+", "", u or "").split("?")[0] or "/"      # noqa: E731
    if m == "Network.requestWillBeSent":
        requests[p["requestId"]] = p["request"]["url"]
    elif m == "Network.responseReceived":
        r = p["response"]
        # 403 у самой страницы LuCI — обычное приглашение войти; favicon у роутера часто нет
        if r["status"] >= 400 and not (r["status"] == 403 and p.get("type") == "Document") and "favicon" not in r["url"]:
            return f"Ответ {int(r['status'])}: {short(r['url'])}"
    elif m == "Network.loadingFailed":
        url = requests.pop(p.get("requestId"), "")
        if not p.get("canceled") and url.startswith("http") and "favicon" not in url:
            return f"Не загрузилось ({p.get('errorText', '')}): {short(url)}"
    elif m == "Runtime.exceptionThrown":
        d = p.get("exceptionDetails") or {}
        text = (d.get("exception") or {}).get("description") or d.get("text") or "ошибка"
        return "Ошибка скрипта: " + text.splitlines()[0][:300]
    elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
        return "Консоль: " + " ".join(str(a.get("value") or a.get("description") or "") for a in p.get("args", []))[:300]
    elif m == "Log.entryAdded" and p["entry"].get("level") == "error" and p["entry"].get("source") != "network":
        return "Страница: " + p["entry"].get("text", "")[:300]
    elif m == "Page.javascriptDialogOpening":
        return "Окно на странице: " + p.get("message", "")[:300]
    return None


class Viewer(threading.Thread):
    """Поток: держит страницу роутера открытой и отдаёт кадры.
    on_frame(jpeg), on_error(текст), on_state(текст, тон ok / busy / warn / err)."""

    def __init__(self, allowed, on_frame, on_error, on_state, page=Page, is_open=None, connect=None):
        super().__init__(daemon=True)
        self.allowed = allowed
        self.on_frame, self.on_error, self.on_state = map(self._alive, (on_frame, on_error, on_state))
        self.make_page, self.connect = page, connect
        self.is_open = is_open or (lambda ip: core.port_open(ip, 80))
        self.stopped = threading.Event()
        self._lock = threading.Lock()
        self._target, self._passwords, self._gen = None, [], 0
        self.frames, self.errors = [], []                   # [(время, jpeg)], [(время, текст)] текущего роутера

    def show(self, ip, passwords=()):
        """Какой адрес показывать (None — роутера нет). Тот же адрес — страница не перезагружается."""
        with self._lock:
            if ip != self._target:
                self._target, self._passwords = ip, [p for p in passwords if p is not None]
                self._gen += 1

    def reload(self):
        with self._lock:
            self._gen += 1

    def new_device(self):
        with self._lock:
            self.frames, self.errors = [], []

    def save(self, root, name, text=""):
        """Последние кадры и ошибки страницы — в папку root/<время>_<name>. Возвращает папку или None."""
        with self._lock:
            frames, errors = list(self.frames), list(self.errors)
        if not frames and not errors:
            return None
        d = os.path.join(root, f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{re.sub(r'[^0-9A-Za-z]+', '-', name).strip('-') or 'router'}")
        os.makedirs(d, exist_ok=True)
        for t, jpg in frames:
            with open(os.path.join(d, f"{datetime.fromtimestamp(t):%H-%M-%S}.jpg"), "wb") as f:
                f.write(jpg)
        with open(os.path.join(d, "ошибки.txt"), "w", encoding="utf-8-sig") as f:
            f.write((text + "\n\n" if text else "") + "Ошибки страницы роутера:\n"
                    + ("\n".join(f"{datetime.fromtimestamp(t):%H:%M:%S}  {e}" for t, e in errors) or "нет") + "\n")
        old = sorted(x for x in os.listdir(root) if re.match(r"\d{4}-\d\d-\d\d_", x))[:-KEEP_SHOTS]
        for x in old:
            shutil.rmtree(os.path.join(root, x), ignore_errors=True)
        return d

    def stop(self):
        self.stopped.set()

    def _alive(self, fn):
        """Окно закрыто — его сигналов уже нет: после остановки ничего не сообщать."""
        def call(*a):
            if self.stopped.is_set():
                return
            try:
                fn(*a)
            except RuntimeError:                            # окно удалено между проверкой и вызовом
                self.stopped.set()
        return call

    def _error(self, text):
        with self._lock:
            if self.errors and self.errors[-1][1] == text:   # страница опрашивает роутер раз в секунды — без повторов
                return
            self.errors.append((time.time(), text))
            del self.errors[:-200]
        self.on_error(text)

    def run(self):
        proxy = page = None
        try:
            self.on_state("Запуск браузера…", "busy")
            proxy = Proxy(self.allowed, self.connect)
            page = self.make_page(proxy.port)
            self._loop(page)
        except BrowserError as e:
            if not self.stopped.is_set():
                self.on_state(f"Картинки не будет: {e}", "err")
        except Exception as e:                              # noqa: BLE001 — наблюдатель не должен мешать настройке
            self.on_state(f"Картинки не будет: {type(e).__name__}: {e}", "err")
        finally:
            if page is not None:
                page.close()
            if proxy is not None:
                proxy.close()

    def _loop(self, page):
        st = {"gen": -1, "opened": False, "tries": [], "requests": {}, "last": None}
        silent = 0
        while not self.stopped.is_set():
            try:
                self._turn(page, st)
                silent = 0
            except BrowserTimeout as e:
                silent += 1
                if silent >= 5:
                    raise
                self._error(f"Страница зависла: {e}")
                st["opened"] = False                        # открыть заново

    def _turn(self, page, st):
        """Один шаг: открыть нужный адрес, собрать ошибки, войти, снять кадр."""
        with self._lock:
            target, gen, passwords = self._target, self._gen, list(self._passwords)
        if gen != st["gen"]:                                # другой адрес или «Обновить»
            st.update(gen=gen, opened=False, tries=passwords)
            st["requests"].clear()
        if not target:
            self.on_state("Роутер не подключён", "")
            page.pump(0.5)
            return
        if not self.is_open(target):
            self.on_state(f"{target} не отвечает — ждём (перезагрузка или нет связи)", "warn")
            st.update(opened=False, tries=passwords)
            page.pump(0.7)
            return
        if not st["opened"]:
            self.on_state(f"Открываю {target}…", "busy")
            page.pump(0)
            res = page.call("Page.navigate", timeout=20, url=f"http://{target}/cgi-bin/luci/")
            if res.get("errorText") and res["errorText"] != "net::ERR_ABORTED":
                self._error(f"Страница не открылась ({res['errorText']})")
                page.pump(1.5)
                return
            st["opened"] = True
        for ev in page.pump(0.8):
            text = page_error(ev, st["requests"])
            if text:
                self._error(text)
        tries = st["tries"]
        expression = LOGIN_JS % (json.dumps(target), json.dumps(tries[0] if tries else None))
        state = page.call("Runtime.evaluate", expression=expression,
                          returnByValue=True).get("result", {}).get("value")
        if state == "blocked":
            st["tries"] = []
            self._error("Автовход остановлен: форма LuCI отправляет данные на другой адрес или без POST")
            return
        self.on_state({"in": f"{target} — веб-интерфейс открыт", "form": f"{target} — страница входа",
                       "sent": f"{target} — вход…"}.get(state, f"{target} — загрузка…"),
                      "ok" if state in ("in", "form") else "busy")
        if state == "sent":                                 # страница сменяется: снимок в этот момент зависает
            st["tries"] = tries[1:]
            return
        jpg = base64.b64decode(page.call("Page.captureScreenshot", timeout=6, format="jpeg", quality=70)["data"])
        if jpg != st["last"]:
            st["last"] = jpg
            with self._lock:
                self.frames.append((time.time(), jpg))
                del self.frames[:-KEEP_FRAMES]
            self.on_frame(jpg)
