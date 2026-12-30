"""
Общее обучение через сервер.

Каждая копия программы выкладывает на сервер свои примеры (снимки + оценки оператора).
Тренер (один компьютер, указан в настройках по имени) забирает примеры всех копий, обучает
модель и выкладывает на сервер файл общей модели. Остальные копии скачивают его и решают
по нему — все копии работают одинаково. Нет связи с сервером — работает последняя модель.

На сервере (папка sync_dir в домашней папке пользователя):
  samples/<номер копии>/info.json                  — какой компьютер, версия, когда
  samples/<номер копии>/<вид>/samples.jsonl        — примеры
  samples/<номер копии>/<вид>/img/*.jpg            — снимки
  model/shared_model.json                          — общая модель от тренера
  checks/<компьютер>/<дата>/<камера_время>/        — проверки считывателя (снимки + result.json)

Проверки считывателя тренер забирает себе (в набор, папка checks) и удаляет с сервера:
с оценкой оператора «хорошо / брак» — сразу в обучение, без оценки — в очередь разметки
(«Обучение» → «Разметить»). Копии (не тренер) раз в сутки удаляют у себя снимки, которые
модели уже не нужны: они есть на сервере / в наборе, а решают копии по общей модели.

Хранилище — сайт УТИ, SFTP или обычная/сетевая папка.
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import uuid
from datetime import datetime

from . import learn


def this_pc():
    return os.environ.get("COMPUTERNAME", "")


def _safe_part(name):
    """Имя, пришедшее с сервера: только базовое имя без разделителей и «..». Иначе None."""
    n = os.path.basename(str(name or ""))
    if not n or n in (".", "..") or ".." in n or any(c in n for c in "\\/:"):
        return None
    return n


def _inside(root, *parts):
    """Путь внутри root (после abspath) или None, если выходит за пределы."""
    base = os.path.abspath(root)
    dst = os.path.abspath(os.path.join(base, *parts))
    try:
        return dst if os.path.commonpath([base, dst]) == base else None
    except ValueError:
        return None


def _known_hosts_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "UTIFlasher", "known_hosts_uti.json")


def _check_host_key(hostname, key):
    """Доверие при первом подключении (TOFU): отпечаток запоминается, дальше должен совпадать."""
    import paramiko
    fp = hashlib.sha256(key.asbytes()).hexdigest()
    path = _known_hosts_path()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    saved = data.get(hostname)
    if saved is None:
        data[hostname] = fp
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as e:
            raise paramiko.SSHException(f"не удалось сохранить отпечаток ключа сервера: {e}") from None
    elif saved != fp:
        raise paramiko.SSHException(f"ключ сервера изменился, возможна подмена ({hostname})")


def _host_policy(paramiko):
    class _TofuPolicy(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            _check_host_key(hostname, key)
    return _TofuPolicy()


def is_trainer(s):
    if getattr(s, "sync_via_site", False):
        return getattr(s, "_site_trainer", False)
    pc = (getattr(s, "sync_trainer_pc", "") or "").strip().upper()
    return bool(pc) and pc == this_pc().upper()


# ============================== хранилища ==============================
class FolderStore:
    """Обычная или сетевая папка (\\\\сервер\\папка, диск Z:)."""

    def __init__(self, root):
        self.root = root

    def _p(self, path):
        return os.path.join(self.root, *path.split("/"))

    def listdir(self, path):
        try:
            return os.listdir(self._p(path))
        except OSError:
            return []

    def read(self, path):
        try:
            with open(self._p(path), "rb") as f:
                return f.read()
        except OSError:
            return None

    def write(self, path, data):
        p = self._p(path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = f"{p}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)

    def get(self, path, local):
        shutil.copyfile(self._p(path), local)
        return True

    def put(self, local, path):
        p = self._p(path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        shutil.copyfile(local, p)

    def remove(self, path):
        """Удалить папку (со всем содержимым) или файл."""
        p = self._p(path)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.exists(p):
            os.remove(p)

    def rmdir(self, path):
        try:
            os.rmdir(self._p(path))
        except OSError:
            pass

    def close(self):
        pass


class SftpStore:
    """Сервер по SSH (SFTP). Пути — относительно sync_dir в домашней папке пользователя."""

    def __init__(self, host, port, user, password, root, timeout=8):
        import paramiko
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(_host_policy(paramiko))
        self.client.connect(host, port=int(port or 22), username=user, password=password, timeout=timeout,
                            banner_timeout=timeout, auth_timeout=timeout, allow_agent=False, look_for_keys=False)
        self.sftp = self.client.open_sftp()
        self.sftp.get_channel().settimeout(60)
        self.root = root.strip("/") or "camera_flasher_training"
        self._made = set()

    def _p(self, path):
        return posixpath.join(self.root, path) if not self.root.startswith("/") else posixpath.join(self.root, path)

    def _mkdirs(self, d):
        if d in self._made or not d:
            return
        parts = d.split("/")
        cur = ""
        for part in parts:
            cur = posixpath.join(cur, part) if cur else part
            if cur in self._made:
                continue
            try:
                self.sftp.stat(cur)
            except OSError:
                try:
                    self.sftp.mkdir(cur)
                except OSError:
                    pass
            self._made.add(cur)

    def listdir(self, path):
        try:
            return self.sftp.listdir(self._p(path))
        except OSError:
            return []

    def read(self, path):
        try:
            with self.sftp.open(self._p(path), "rb") as f:
                return f.read()
        except OSError:
            return None

    def write(self, path, data):
        p = self._p(path)
        self._mkdirs(posixpath.dirname(p))
        tmp = f"{p}.{uuid.uuid4().hex[:6]}.tmp"
        with self.sftp.open(tmp, "wb") as f:
            f.write(data)
        self.sftp.posix_rename(tmp, p)                      # читатели не увидят файл наполовину

    def get(self, path, local):
        self.sftp.get(self._p(path), local)
        return True

    def put(self, local, path):
        p = self._p(path)
        self._mkdirs(posixpath.dirname(p))
        self.sftp.put(local, p)

    def remove(self, path):
        """Удалить папку (со всем содержимым) или файл."""
        import stat
        p = self._p(path)
        try:
            items = self.sftp.listdir_attr(p)
        except OSError:
            try:
                self.sftp.remove(p)
            except OSError:
                pass
            return
        for a in items:
            sub = f"{path}/{a.filename}"
            if stat.S_ISDIR(a.st_mode or 0):
                self.remove(sub)
            else:
                try:
                    self.sftp.remove(self._p(sub))
                except OSError:
                    pass
        self.rmdir(path)

    def rmdir(self, path):
        try:
            self.sftp.rmdir(self._p(path))
        except OSError:
            pass

    def close(self):
        try:
            self.sftp.close()
        finally:
            self.client.close()


_last_ok_host = None                                   # ответивший в прошлый раз — пробуется первым


def sync_hosts(s):
    """Только адреса из настроек, ответивший в прошлый раз — первым."""
    hosts = [h for h in re.split(r"[,;\s]+", (getattr(s, "sync_host", "") or "").strip()) if h]
    if _last_ok_host in hosts:
        hosts.remove(_last_ok_host)
        hosts.insert(0, _last_ok_host)
    return hosts


def open_store(s):
    global _last_ok_host
    if getattr(s, "sync_via_site", False):
        from .syncaccess import TrainingStore
        store = TrainingStore(s)
        s._site_trainer = store.trainer
        s._site_trainer_name = store.trainer_name
        return store
    host = (getattr(s, "sync_host", "") or "").strip()
    if not host:
        raise ValueError("Сервер обучения не указан")
    if os.path.isdir(host) or host.startswith("\\\\"):
        return FolderStore(host)
    if not s.sync_user or not s.sync_password:
        raise ValueError("Укажите пользователя и пароль сервера в окне «Обучение»")
    hosts = sync_hosts(s)
    errors = []
    for h in hosts:
        try:
            store = SftpStore(h, getattr(s, "sync_port", 22), s.sync_user, s.sync_password, s.sync_dir)
        except Exception as e:                          # noqa: BLE001 — нет связи / отказ: следующий адрес
            if len(hosts) == 1:
                raise
            errors.append(f"{h} — {type(e).__name__}: {e}")
            continue
        _last_ok_host = h
        return store
    raise OSError("нет связи с сервером обучения ни по одному адресу: " + "; ".join(errors))


# ============================== синхронизация ==============================
def push_samples(lr, store, version="", have_out=None):
    """Свои примеры — на сервер (только недостающие снимки + список примеров).
    have_out — dict: сюда {вид: имена снимков, которые точно есть на сервере}."""
    cid = getattr(store, "prefix", "") + lr.copy_id()
    counts = {}
    sent = 0
    for kind in learn.KINDS:
        rows = lr.own_rows(kind)
        base = f"samples/{cid}/{kind}"
        have = set(store.listdir(f"{base}/img"))
        for r in rows:
            for rel in r.get("images", []):
                name = rel.replace(os.sep, "/").split("/")[-1]
                src = os.path.join(lr._dir(kind), rel)
                if name not in have and os.path.exists(src):
                    store.put(src, f"{base}/img/{name}")
                    have.add(name)
                    sent += 1
        lines = [json.dumps(dict(r, images=["img/" + p.replace(os.sep, "/").split("/")[-1]
                                            for p in r.get("images", [])]), ensure_ascii=False) for r in rows]
        store.write(f"{base}/samples.jsonl", ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8"))
        counts[kind] = len(rows)
        if have_out is not None:
            have_out[kind] = have
    store.write(f"samples/{cid}/info.json", json.dumps({
        "copy_id": cid, "computer": this_pc(), "version": version, "counts": counts,
        "time": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1).encode("utf-8"))
    return counts, sent


def pull_samples(lr, store):
    """Тренер: примеры всех остальных копий — к себе. {номер копии: {вид: (добавлено, обновлено)}}."""
    me = getattr(store, "prefix", "") + lr.copy_id()
    out = {}
    for cid in store.listdir("samples"):
        if cid == me or cid.startswith("."):
            continue
        res = {}
        for kind in learn.KINDS:
            base = f"samples/{cid}/{kind}"
            raw = store.read(f"{base}/samples.jsonl")
            if not raw:
                continue
            rows = [json.loads(x) for x in raw.decode("utf-8").splitlines() if x.strip()]

            def fetch(rel, dst, base=base):
                return store.get(f"{base}/{rel.replace(os.sep, '/')}", dst)
            res[kind] = lr.merge_rows(kind, rows, fetch, cid)
        out[cid] = res
    return out


def pull_checks(lr, store):
    """Тренер: проверки считывателя с сервера — к себе в набор (папка checks), с сервера удаляются.
    С оценкой оператора — пример для обучения, без оценки — ждут разметки. Возвращает (с оценкой, без)."""
    root = os.path.join(lr.root, learn.CHECKS_DIR)
    labeled = unlabeled = 0
    for pc in store.listdir("checks"):
        spc = _safe_part(pc)
        for day in (store.listdir(f"checks/{pc}") if spc else []):
            sday = _safe_part(day)
            for rec in (store.listdir(f"checks/{pc}/{day}") if sday else []):
                srec = _safe_part(rec)
                if not srec:
                    continue
                base = f"checks/{pc}/{day}/{rec}"
                raw = store.read(f"{base}/result.json")
                if not raw:
                    continue                                 # запись ещё не дописана (result.json — последним)
                try:
                    data = json.loads(raw.decode("utf-8"))
                except ValueError:
                    data = {}
                dst = _inside(root, spc, sday, srec)
                if not dst:
                    continue
                os.makedirs(dst, exist_ok=True)
                ok = True
                for name in store.listdir(base):
                    if name.endswith(".tmp") or name == "result.json":
                        continue
                    target = _inside(dst, _safe_part(name) or "")
                    if not target or target == dst:
                        ok = False
                        continue
                    try:
                        ok = bool(store.get(f"{base}/{name}", target)) and ok
                    except Exception:                        # noqa: BLE001 — останется на сервере до следующего раза
                        ok = False
                if not ok:
                    continue
                with open(os.path.join(dst, "result.json"), "wb") as f:
                    f.write(raw)
                th = os.path.normpath(os.path.join(dst, "thermal.jpg"))
                label = data.get("label")
                if label in ("good", "bad") and os.path.exists(th):
                    try:
                        feats = learn.features("thermal", [th])
                        lr.add("thermal", th, [th], feats, label == "good",
                               {"serial": data.get("serial", ""), "by": "operator", "from": "reader",
                                "pc": data.get("pc", pc)}, retrain=False)
                        labeled += 1
                    except Exception:                        # noqa: BLE001 — битый снимок: останется на разметку
                        unlabeled += 1
                else:
                    unlabeled += 1
                store.remove(base)
            store.rmdir(f"checks/{pc}/{day}")
    if labeled:
        lr.retrain("thermal")
    return labeled, unlabeled


CLEAN_AGE = 86400            # копии: удалять снимки старше суток


def _old(path, now):
    try:
        return os.path.getmtime(path) < now - CLEAN_AGE
    except OSError:
        return False


def clean_copy(s, lr, have, now=None):
    """Копия (не тренер), раз в сутки: удалить снимки, которые модели уже не нужны —
    размеченные снимки журналов (копии — в наборе), снимки проверок (уже в очереди/на сервере)
    и снимки набора, которые точно есть на сервере. Возвращает (файлов, байт)."""
    import time as _time
    now = now or _time.time()
    files = []
    logs = s.logs_dir()
    try:
        files += lr.cleanable_logs(logs, days=1, now=now)[0]
    except OSError:
        pass
    cdir = os.path.join(logs, "checks")
    if os.path.isdir(cdir):
        files += [os.path.join(cdir, f) for f in os.listdir(cdir)
                  if f.lower().endswith(".jpg") and _old(os.path.join(cdir, f), now)]
    for kind, names in (have or {}).items():
        for r in lr.own_rows(kind):
            for rel in r.get("images", []):
                p = os.path.join(lr._dir(kind), rel)
                if rel.replace(os.sep, "/").split("/")[-1] in names and _old(p, now):
                    files.append(p)
    done = size = 0
    for p in dict.fromkeys(files):
        try:
            n = os.path.getsize(p)
            os.remove(p)
            done += 1
            size += n
        except OSError:
            pass
    return done, size


def _clean_due(lr):
    """Раз в сутки: True — пора (отметка ставится сразу)."""
    p = os.path.join(lr.root, "last_clean.txt")
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        with open(p, encoding="utf-8") as f:
            if f.read().strip() == today:
                return False
    except OSError:
        pass
    try:
        os.makedirs(lr.root, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(today)
    except OSError:
        return False
    return True


def publish_model(lr, store, version=""):
    models = {}
    for kind in learn.KINDS:
        m = lr.own_model(kind)
        if "w" in m:
            models[kind] = m
    if not models:
        return None                                          # своей модели нет (пустой набор) — общую не трогаем
    data = {"time": datetime.now().isoformat(timespec="seconds"), "computer": this_pc(),
            "copy_id": lr.copy_id(), "version": version, "models": models}
    old = store.read("model/shared_model.json")
    if old:
        try:
            prev = json.loads(old.decode("utf-8")).get("models", {})
            if set(prev) - set(models):
                return None                                  # у тренера моделей меньше, чем в общей (набор потерян?) — не затирать
            if all(prev.get(k, {}).get("trained") == m.get("trained") for k, m in models.items()) \
                    and set(prev) == set(models):
                return None                                  # модель не изменилась — не трогаем
        except ValueError:
            pass
    store.write("model/shared_model.json", json.dumps(data, ensure_ascii=False).encode("utf-8"))
    return data


def pull_model(lr, store):
    raw = store.read("model/shared_model.json")
    if not raw:
        return None
    data = json.loads(raw.decode("utf-8"))
    if not any("w" in m for m in (data.get("models") or {}).values()):
        return None                                          # пустая общая модель — оставить прежнюю
    cur = lr.shared() or {}
    if data.get("time") != cur.get("time"):
        lr.set_shared(data)
        return data
    return None


def drop_false_trainer(s, lr, store):
    """Копия отмечена тренером, но своей обученной модели у неё нет, а на сервере общая модель есть —
    снять с неё роль тренера: иначе она отбрасывает общую модель и пишет «нет модели» (2026-11-25,
    после переноса во флешер УТИ набор остался в старой папке). Новый тренер при пустом сервере не трогается.
    True — роль снята (настройка сохранена)."""
    if any("w" in lr.own_model(k) for k in learn.KINDS):
        return False
    raw = store.read("model/shared_model.json")
    try:
        models = (json.loads(raw.decode("utf-8")) if raw else {}).get("models") or {}
    except ValueError:
        return False
    if not any("w" in m for m in models.values()):
        return False
    s.sync_trainer_pc = ""
    try:
        s.save()
    except OSError:
        pass
    return True


CHECKS_MIN_AGE = 600        # проверки считывателя моложе 10 мин обмен не трогает: оператор может ещё оценить


def sync(s, lr, version=""):
    """Один обмен с сервером. Возвращает отчёт (dict); ошибки сети — исключением."""
    store = open_store(s)
    try:
        rep = {"trainer": is_trainer(s), "time": datetime.now().strftime("%H:%M:%S")}
        via_site = getattr(s, "sync_via_site", False)
        if via_site:
            rep["trainer"] = store.trainer
            rep["trainer_name"] = store.trainer_name
        if not via_site and rep["trainer"] and drop_false_trainer(s, lr, store):
            rep["trainer"], rep["trainer_dropped"] = False, True
        have = {}
        rep["pushed"], rep["sent_images"] = push_samples(lr, store, version, have)
        if getattr(s, "checks_upload", True):
            from . import checks
            rep["checks_sent"] = checks.upload(s, store, min_age=CHECKS_MIN_AGE)[0]
        if rep["trainer"]:
            rep["pulled"] = pull_samples(lr, store)
            rep["checks"] = pull_checks(lr, store)
            if getattr(s, "synthetic_on", True):          # искусственный брак — и для новых хороших
                for k in learn.KINDS:
                    lr.add_synthetic(k)
            rep["published"] = publish_model(lr, store, version) is not None
            if via_site and not any("w" in lr.own_model(k) for k in learn.KINDS):
                rep["model"] = pull_model(lr, store) is not None
            else:
                lr.set_shared(None)
        else:
            rep["model"] = pull_model(lr, store) is not None
            # копия чистит свои снимки раз в сутки — только когда тренер назначен (он хранит всё)
            if not via_site and (getattr(s, "sync_trainer_pc", "") or "").strip() and _clean_due(lr):
                rep["cleaned"] = clean_copy(s, lr, have)
        return rep
    finally:
        store.close()


def describe(rep):
    """Короткая строка для журнала / окна."""
    sent = sum(rep.get("pushed", {}).values())
    parts = [f"отправлено примеров {sent} (новых снимков {rep.get('sent_images', 0)})"]
    if "trainer_name" in rep and not rep["trainer_name"]:
        parts.append("тренер не назначен: сайт УТИ → Станции → Обучение камер")
    if rep.get("checks_sent"):
        parts.append(f"отправлено проверок считывателя {rep['checks_sent']}")
    if rep.get("trainer_dropped"):
        parts.append("роль тренера снята: своей модели нет, решает общая модель с сервера")
    if rep.get("trainer"):
        got = sum(a + u for r in rep.get("pulled", {}).values() for a, u in r.values())
        parts.append(f"получено с других копий {got} из {len(rep.get('pulled', {}))} копий")
        lab, unl = rep.get("checks") or (0, 0)
        if lab or unl:
            parts.append(f"принято проверок считывателя {lab + unl} (с оценкой {lab}, на разметку {unl})")
        parts.append("общая модель опубликована" if rep.get("published") else "модель не изменилась")
    else:
        parts.append("получена новая общая модель" if rep.get("model") else "общая модель без изменений")
        if rep.get("cleaned") and rep["cleaned"][0]:
            parts.append(f"очищено старых снимков {rep['cleaned'][0]} ({rep['cleaned'][1] / 2 ** 20:.0f} МБ)")
    return "; ".join(parts)
