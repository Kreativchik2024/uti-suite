"""
Снимки «Проверить камеру» (считыватель): оценка ИИ и отправка на сервер обучения.

После проверки снимки дневной и ночной камеры оцениваются теми же моделями, что у флешера:
  тепловизор — основная модель (признаки шума) + нейросеть, вердикт «хорошо / брак / не уверена»;
  дневная — резкость, яркость, стрелка (если есть в кадре).
Снимки + результаты проверки и ИИ складываются в очередь (папка данных, checks_outbox) и
отправляются на сервер обучения (тот же, что для общего обучения):

  <sync_dir>/checks/<компьютер>/<ГГГГ-ММ-ДД>/<номер камеры>_<ЧЧММСС>/
      day.jpg, thermal.jpg   — снимки
      zoom_before/in/out.jpg — зум: до / приближение / после
      result.json            — камера, проверка (пункты ✔/✖), оценка ИИ, версия программы
      (последним — result.json: есть он — запись полная, её можно забирать)

Нет связи — записи ждут в очереди и уходят при следующей проверке.
Оператор в окне итога может оценить снимок ночной камеры («хорошо» / «брак») — label в result.json.
Тренер (sync.pull_checks) забирает записи к себе: с оценкой — в обучение, без — на разметку.
"""

import json
import os
import re
import shutil
import threading
from datetime import datetime

from . import learn
from .settings import data_dir

_LOCK = threading.Lock()
SERVER_DIR = "checks"
ZOOM_NAMES = ("zoom_before.jpg", "zoom_in.jpg", "zoom_out.jpg")


def outbox():
    return os.path.join(data_dir(), "checks_outbox")


# ============================== оценка ИИ ==============================
def _verdict(prob, net, odd):
    """Как в review (режим auto): «хорошо» — обе модели уверены, «брак» — уверенный брак любой."""
    if prob is None and net is None:
        return "нет модели"
    if (prob is not None and prob <= learn.AUTO_LO) or (net is not None and net <= learn.AUTO_LO
                                                        and (prob is None or prob < learn.AUTO_HI)):
        return "брак"
    if (prob is None or prob >= learn.AUTO_HI) and (net is None or net >= learn.AUTO_HI) and not odd:
        return "хорошо"
    return "не уверена"


def analyze_thermal(s, path):
    out = {"verdict": "нет снимка"}
    if not path or not os.path.exists(path):
        return out
    lr = learn.get(s.dataset_dir())
    try:
        feats = learn.features("thermal", [path])
    except Exception as e:                               # noqa: BLE001 — битый снимок
        return {"verdict": "не прочитан", "error": str(e)}
    prob = lr.predict("thermal", feats)
    net = lr.predict_net("thermal", [path]) if getattr(s, "net_enabled", True) else None
    odd = list(dict.fromkeys(lr.unfamiliar("thermal", feats)))
    out.update({"model": prob, "net": net, "unfamiliar": odd, "features": feats,
                "describe": learn.describe("thermal", feats), "ready": bool(lr.stats("thermal").get("ready")),
                "verdict": _verdict(prob, net, odd)})
    return out


DAY_SHARP_MIN = 150          # как SHARP_MIN у флешера: ниже — кадр нерезкий / пустой


def analyze_day(path):
    from . import vision
    out = {"verdict": "нет снимка"}
    if not path or not os.path.exists(path):
        return out
    try:
        import numpy as np
        sharp, small = vision.image_metrics(path)
        out["sharpness"] = round(float(sharp), 1)
        out["brightness"] = round(float(np.asarray(small, dtype=np.float32).mean()), 1)
    except Exception as e:                               # noqa: BLE001
        return {"verdict": "не прочитан", "error": str(e)}
    try:
        arrow = vision.detect_arrow(path)
    except Exception:                                    # noqa: BLE001
        arrow = None
    out["arrow"] = {"angle": round(float(arrow["angle"]), 1), "up": bool(arrow["up"])} if arrow else None
    problems = []
    if out["sharpness"] < DAY_SHARP_MIN:
        problems.append(f"нерезкий кадр ({out['sharpness']:.0f})")
    if out["brightness"] < 15:
        problems.append("кадр почти чёрный")
    elif out["brightness"] > 245:
        problems.append("кадр засвечен")
    if arrow and not arrow["up"]:
        problems.append("стрелка вниз — картинка перевёрнута?")
    out["problems"] = problems
    out["verdict"] = "замечания" if problems else "хорошо"
    return out


def analyze_zoom(s, zoom):
    """zoom — из check_camera: images (до / приближение / после), z (положения), problems (правила)."""
    imgs = [p for p in (zoom or {}).get("images", []) if p and os.path.exists(p)]
    if len(imgs) != 3:
        return {"verdict": "нет снимка"}
    problems = list(zoom.get("problems") or [])
    extra = {"z": list(zoom.get("z") or []), "problems": len(problems)}
    lr = learn.get(s.dataset_dir())
    try:
        feats = learn.features("zoom", imgs, extra)
    except Exception as e:                               # noqa: BLE001
        return {"verdict": "не прочитан", "error": str(e)}
    prob = lr.predict("zoom", feats)
    net = lr.predict_net("zoom", imgs) if getattr(s, "net_enabled", True) else None   # нейросеть дневной камеры
    odd = list(dict.fromkeys(lr.unfamiliar("zoom", feats)))
    verdict = _verdict(prob, net, odd)
    if verdict == "хорошо" and problems:                 # «хорошо» — только если и правила согласны
        verdict = "не уверена"
    if verdict == "нет модели":
        verdict = "замечания" if problems else "хорошо (по правилам)"
    return {"model": prob, "net": net, "unfamiliar": odd, "features": feats, "problems": problems, "z": extra["z"],
            "describe": learn.describe("zoom", feats), "ready": bool(lr.stats("zoom").get("ready")),
            "verdict": verdict}


def analyze(s, images, zoom=None):
    """images — [(подпись, путь)] из check_camera: [0] дневная, [1] ночная; zoom — цикл зума.
    Возвращает dict ИИ."""
    paths = {i: p for i, (_, p) in enumerate(images or [])}
    return {"day": analyze_day(paths.get(0)), "thermal": analyze_thermal(s, paths.get(1)),
            "zoom": analyze_zoom(s, zoom)}


def summary(ai):
    """Короткие строки для журнала и окна итога."""
    lines = []
    d, t = ai.get("day", {}), ai.get("thermal", {})
    if d.get("verdict") not in (None, "нет снимка"):
        extra = f"резкость {d['sharpness']:.0f}, яркость {d['brightness']:.0f}" if "sharpness" in d else ""
        if d.get("arrow"):
            extra += f", стрелка {'вверх' if d['arrow']['up'] else 'ВНИЗ'}"
        lines.append(("Дневная камера", d["verdict"], "; ".join(d.get("problems") or []) or extra))
    if t.get("verdict") not in (None, "нет снимка"):
        parts = []
        if t.get("model") is not None:
            parts.append(f"модель {t['model'] * 100:.0f}%")
        if t.get("net") is not None:
            parts.append(f"нейросеть {t['net'] * 100:.0f}%")
        if t.get("unfamiliar"):
            parts.append("необычно: " + "; ".join(t["unfamiliar"]))
        if t.get("model") is not None and not t.get("ready"):
            parts.append("модель ещё учится")
        lines.append(("Ночная камера (шум)", t["verdict"], ", ".join(parts)))
    z = ai.get("zoom", {})
    if z.get("verdict") not in (None, "нет снимка"):
        parts = []
        if z.get("model") is not None:
            parts.append(f"модель {z['model'] * 100:.0f}%")
        if z.get("net") is not None:
            parts.append(f"нейросеть {z['net'] * 100:.0f}%")
        if z.get("problems"):
            parts.append("; ".join(z["problems"]))
        if z.get("unfamiliar"):
            parts.append("необычно: " + "; ".join(z["unfamiliar"]))
        lines.append(("Зум", z["verdict"], ", ".join(parts)))
    return lines


# ============================== очередь и отправка ==============================
def _safe(v):
    return re.sub(r"[^0-9A-Za-z_-]", "_", v or "camera")


def enqueue(res, ai, version=""):
    """Запись проверки — в очередь на сервер. Возвращает папку записи."""
    now = datetime.now()
    rec = os.path.join(outbox(), f"{now:%Y-%m-%d}", f"{_safe(res.get('serial'))}_{now:%H%M%S}")
    os.makedirs(rec, exist_ok=True)
    names = {0: "day.jpg", 1: "thermal.jpg"}
    files = {}
    srcs = [(names[i], p) for i, (_, p) in enumerate(res.get("images") or []) if i in names]
    srcs += list(zip(ZOOM_NAMES, res.get("zoom_images") or []))
    for name, path in srcs:
        if path and os.path.exists(path):
            shutil.copy2(path, os.path.join(rec, name))
            files[name] = True
    data = {
        "serial": res.get("serial", ""), "ip": res.get("ip"), "time": now.isoformat(timespec="seconds"),
        "pc": os.environ.get("COMPUTERNAME", ""), "version": version,
        "check": {"results": [{"name": n, "ok": k, "detail": d} for n, k, d in res.get("results") or []],
                  "start_step": res.get("start_step"), "error": res.get("error", "")},
        "zoom": {k: (res.get("zoom") or {}).get(k) for k in ("z", "problems")},
        "ai": ai, "images": sorted(files), "label": None,     # label — для разметки человеком/моделью позже
    }
    with open(os.path.join(rec, "result.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=str)
    return rec


def set_label(rec, label):
    """Оценка оператора снимка ночной камеры: "good" / "bad" (None — снять). False — записи уже нет
    (ушла на сервер)."""
    p = os.path.join(rec or "", "result.json")
    with _LOCK:
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return False
        data.update(label=label, label_kind="thermal", labeled_by="operator" if label else None)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, default=str)
        os.replace(tmp, p)
        return True


def pending():
    """Записи в очереди (полные — с result.json), старые первыми."""
    root, out = outbox(), []
    if not os.path.isdir(root):
        return out
    for day in sorted(os.listdir(root)):
        dd = os.path.join(root, day)
        if os.path.isdir(dd):
            out += [os.path.join(dd, r) for r in sorted(os.listdir(dd))
                    if os.path.exists(os.path.join(dd, r, "result.json"))]
    return out


def _age(rec):
    try:
        return datetime.now().timestamp() - os.path.getmtime(os.path.join(rec, "result.json"))
    except OSError:
        return 0


def upload(s, store=None, exclude=(), min_age=0):
    """Отправить очередь на сервер. Возвращает (отправлено, осталось); ошибка связи — исключением.
    store — сервер обучения (FolderStore/SFTP; обмен передаёт своё соединение); иначе — открыть из настроек.
    exclude — записи, которые пока не отправлять (окно итога открыто — оператор ещё может оценить).
    min_age — отправлять только записи старше стольких секунд (обмен по таймеру не трогает свежие)."""
    from . import sync
    skip = {os.path.normcase(os.path.normpath(r)) for r in exclude if r}
    with _LOCK:
        recs = [r for r in pending() if os.path.normcase(os.path.normpath(r)) not in skip
                and (not min_age or _age(r) >= min_age)]
        if not recs:
            return 0, len(pending())
        own = store is None
        store = store or sync.open_store(s)
        sent = 0
        try:
            pc = getattr(store, "prefix", "") + _safe(os.environ.get("COMPUTERNAME", "") or "pc")
            for rec in recs:
                day = os.path.basename(os.path.dirname(rec))
                base = f"{SERVER_DIR}/{pc}/{day}/{os.path.basename(rec)}"
                for name in ("day.jpg", "thermal.jpg") + ZOOM_NAMES:
                    p = os.path.join(rec, name)
                    if os.path.exists(p):
                        store.put(p, f"{base}/{name}")
                with open(os.path.join(rec, "result.json"), "rb") as f:
                    store.write(f"{base}/result.json", f.read())     # последним: запись полная
                shutil.rmtree(rec, ignore_errors=True)
                sent += 1
        finally:
            if own:
                store.close()
        for d in os.listdir(outbox()):                   # пустые папки дней
            try:
                os.rmdir(os.path.join(outbox(), d))
            except OSError:
                pass
        return sent, len(pending())
