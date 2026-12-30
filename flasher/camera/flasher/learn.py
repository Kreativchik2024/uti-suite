"""
Обучаемая проверка снимков: «зум в порядке?» и «шум на тепловизоре?».

Оператор отвечает «Всё хорошо» / «Брак» по снимкам → пример сохраняется (снимки копируются
в папку набора данных) → модель переобучается. Когда примеров обоих видов достаточно и модель
уверена, она решает сама; сомнительные случаи по-прежнему уходят оператору.

Модель — логистическая регрессия на числовых признаках снимков (numpy, без тяжёлых библиотек).
Признаки:
  тепловизор — «зерно»: разница кадра и его медианного сглаживания (доля шумных точек, по какой
               площади кадра они разбросаны), резкость, контраст, яркость;
  зум        — резкость снимков до / приближение / после, насколько они отличаются, положения зума.
"""

import json
import math
import os
import re
import shutil
import threading
import uuid
import zipfile
from datetime import datetime

from .journals import open_journal

KINDS = {"zoom": "Зум и фокус", "thermal": "Шум тепловизора"}
MIN_GOOD, MIN_BAD = 8, 3          # меньше примеров — модель только подсказывает, решает оператор
CHECKS_DIR = "checks"         # в наборе (у тренера): проверки считывателя с сервера
AUTO_HI, AUTO_LO = 0.90, 0.10     # уверенность, с которой модель решает сама
SYN_WEIGHT = 0.5                  # вес искусственного примера брака относительно настоящего

# Признаки, по которым снимок сравнивается с диапазоном настоящих хороших примеров
# (+1 — опасно, если больше; −1 — если меньше). Вне диапазона модель одна «хорошо» не ставит.
GUARD = {
    "thermal": {"log_noisy_15": 1, "log_fine3": 1, "log_fine5": 1, "hf_share": 1, "band_col": 1, "band_row": 1},
    "zoom": {"log_sharp_before": -1, "log_sharp_in": -1, "log_sharp_out": -1, "out_vs_before": -1,
             "diff_before_in": -1, "diff_before_out": 1},
}
GUARD_TEXT = {
    "log_noisy_15": "зерна больше, чем на всех хороших снимках",
    "log_fine3": "мелкой ряби больше, чем на всех хороших снимках",
    "log_fine5": "мелкой ряби больше, чем на всех хороших снимках",
    "hf_share": "высоких частот (ряби) больше, чем на всех хороших снимках",
    "band_col": "вертикальные полосы сильнее, чем на хороших снимках",
    "band_row": "горизонтальные полосы сильнее, чем на хороших снимках",
    "log_sharp_before": "снимок «до» менее резкий, чем у хороших",
    "log_sharp_in": "приближение менее резкое, чем у хороших",
    "log_sharp_out": "снимок «после» менее резкий, чем у хороших",
    "out_vs_before": "после возврата резкость упала сильнее, чем у хороших",
    "diff_before_in": "при приближении картинка изменилась меньше, чем у хороших",
    "diff_before_out": "после возврата картинка отличается от исходной сильнее, чем у хороших",
}

THERMAL_NAMES = ("thermal.jpg", "verify_thermal.jpg", "verify_thermal_repeat.jpg")
ZOOM_RE = re.compile(r"^zoom_(\w+?)_before\.jpg$")
ZOOM_LOG_RE = re.compile(r"Зум: (\S+) → (\S+) → (\S+)")


# ============================== признаки ==============================
def _gray(path, width=640):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)   # кириллица в пути
    if img is None:
        raise ValueError(f"Не читается снимок: {path}")
    h, w = img.shape
    return cv2.resize(img, (width, max(1, int(h * width / w))), interpolation=cv2.INTER_AREA)


def thermal_features(path):
    import cv2
    import numpy as np
    g = _gray(path)
    gf = g.astype(np.float32)
    resid = np.abs(gf - cv2.medianBlur(g, 5).astype(np.float32))      # «зерно», которого нет в сглаженном кадре
    noisy = resid > 15
    h, w = noisy.shape
    bh, bw = h // 16, w // 16
    blocks = noisy[:bh * 16, :bw * 16].reshape(16, bh, 16, bw).mean(axis=(1, 3))
    lap = cv2.Laplacian(gf, cv2.CV_32F)
    hp = gf - cv2.GaussianBlur(gf, (0, 0), 3)
    var = float(gf.var()) or 1.0
    f = {
        "resid_mean": float(resid.mean() / 255),
        "noisy_15": float(noisy.mean()),
        "noisy_40": float((resid > 40).mean()),
        "noisy_area": float((blocks > 0.05).mean()),        # какая часть кадра в «зерне»
        "noisy_area_heavy": float((blocks > 0.2).mean()),
        "log_sharp": math.log1p(float(lap.var())),
        "hp_ratio": float(hp.var() / var),
        "std": float(gf.std() / 255),
        "mean": float(gf.mean() / 255),
        "log_noisy_15": math.log10(float(noisy.mean()) + 1e-4),
    }
    f.update(_fine_features(path))
    return f


def _fine_features(path):
    """Мелкая рябь — на ПОЛНОМ разрешении (уменьшение кадра её усредняет) и только на ровных
    участках кадра (края предметов — не рябь): доля «зёрен» слабее порога 15, полосы по строкам
    и столбцам, доля высоких частот в спектре."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"Не читается снимок: {path}")
    if img.shape[1] > 1280:
        img = cv2.resize(img, (1280, int(img.shape[0] * 1280 / img.shape[1])), interpolation=cv2.INTER_AREA)
    g = img.astype(np.float32)
    hp = g - cv2.GaussianBlur(g, (0, 0), 1.2)
    sm = cv2.GaussianBlur(g, (0, 0), 2)
    grad = np.hypot(cv2.Sobel(sm, cv2.CV_32F, 1, 0), cv2.Sobel(sm, cv2.CV_32F, 0, 1))
    flat = grad < np.percentile(grad, 40)
    a = np.abs(hp[flat]) if flat.any() else np.abs(hp).ravel()
    hp8 = g - cv2.GaussianBlur(g, (0, 0), 8)

    def banding(v):
        v = v.astype(np.float32)
        return float(np.std(v - cv2.GaussianBlur(v.reshape(1, -1), (0, 0), 3).ravel()))
    small = cv2.resize(g, (512, max(1, int(g.shape[0] * 512 / g.shape[1]))), interpolation=cv2.INTER_AREA)
    F = np.abs(np.fft.fft2(small - small.mean()))
    fy = np.abs(np.fft.fftfreq(F.shape[0]))[:, None] * 2
    fx = np.abs(np.fft.fftfreq(F.shape[1]))[None, :] * 2
    r = np.hypot(fy, fx)
    hf = float(F[(r > 0.5) & (r <= 1)].sum() / max(float(F[r > 0.02].sum()), 1e-6))
    fine3, fine5 = float((a > 3).mean()), float((a > 5).mean())
    return {
        "log_fine3": math.log10(fine3 + 1e-4),        # слабое «зерно» на ровных участках
        "log_fine5": math.log10(fine5 + 1e-4),
        "fine_sigma": float(a.mean()),
        "band_col": banding(hp8.mean(0)),              # вертикальные полосы
        "band_row": banding(hp8.mean(1)),              # горизонтальные полосы
        "hf_share": hf,
    }


def zoom_features(paths, zvals=None, problems=0):
    """paths = [до, приближение, после]; zvals = (z0, z1, z2) или None."""
    import cv2
    import numpy as np
    g = [_gray(p, 480).astype(np.float32) for p in paths]
    sharp = [float(cv2.Laplacian(x, cv2.CV_32F).var()) for x in g]
    th = [cv2.resize(x, (64, 36), interpolation=cv2.INTER_AREA) for x in g]

    def diff(a, b):
        return float(np.abs(a - b).mean() / 255)
    s0 = max(sharp[0], 1.0)
    f = {
        "log_sharp_before": math.log1p(sharp[0]),
        "log_sharp_in": math.log1p(sharp[1]),
        "log_sharp_out": math.log1p(sharp[2]),
        "out_vs_before": min(sharp[2] / s0, 3.0),          # вернулась ли резкость
        "log_in_vs_before": math.log((sharp[1] + 1) / (s0 + 1)),
        "diff_before_in": diff(th[0], th[1]),              # изменилась ли картинка при приближении
        "diff_before_out": diff(th[0], th[2]),             # вернулась ли картинка
        "diff_in_out": diff(th[1], th[2]),
        "rule_problems": float(problems),
        "has_z": 0.0, "z_gain": 0.0, "z_return": 0.0,
    }
    z = list(zvals) if zvals else []
    if len(z) == 3 and all(isinstance(v, (int, float)) for v in z):
        span = max(abs(z[1] - z[0]), 1)
        f.update(has_z=1.0, z_gain=float(z[1] - z[0]) / 100, z_return=float(abs(z[2] - z[0])) / span)
    return f


def thermal_view(path):
    """Картинка для оператора: центр кадра ×2 с усиленным контрастом (CLAHE) — лёгкая рябь,
    незаметная на целом кадре, здесь видна. Пишется рядом: <имя>_view.jpg. None — не вышло."""
    import cv2
    import numpy as np
    try:
        g = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)
        if g is None:
            return None
        h, w = g.shape
        c = g[h // 4:h // 4 + h // 2, w // 4:w // 4 + w // 2]
        c = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(c)
        c = cv2.resize(c, (w, h), interpolation=cv2.INTER_NEAREST)
        out = os.path.splitext(path)[0] + "_view.jpg"
        ok, buf = cv2.imencode(".jpg", c, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            return None
        buf.tofile(out)
        return out
    except Exception:
        return None


def display(kind, images):
    """Снимки и подписи для окна оценки (у тепловизора добавляется увеличенный центр)."""
    if kind == "thermal":
        v = thermal_view(images[0])
        return (list(images) + [v], ["Тепловизор", "Центр ×2, контраст"]) if v else (list(images), ["Тепловизор"])
    return list(images), ["До", "Приближение", "После"]


def features(kind, images, extra=None):
    extra = extra or {}
    if kind == "thermal":
        return thermal_features(images[0])
    return zoom_features(images, extra.get("z"), extra.get("problems", 0))


FEATURE_VERSION = {"thermal": 2, "zoom": 1}    # сменились признаки → пересчитать по сохранённым снимкам


def describe(kind, f):
    """Короткая подсказка оператору по признакам (без модели)."""
    if kind == "thermal":
        return (f"Зерно: {f['noisy_15'] * 100:.1f}% точек, по площади кадра {f['noisy_area'] * 100:.0f}%"
                + (f"; мелкая рябь: {10 ** f['log_fine3'] * 100:.1f}%, ВЧ {f['hf_share'] * 100:.0f}%"
                   if "hf_share" in f else ""))
    return (f"Резкость до/после: {math.expm1(f['log_sharp_before']):.0f} / {math.expm1(f['log_sharp_out']):.0f}, "
            f"кадр при приближении изменился на {f['diff_before_in'] * 100:.0f}%, "
            f"вернулся с отличием {f['diff_before_out'] * 100:.0f}%")


# ============================== модель ==============================
def _train(X, y, l2=0.3, iters=3000, lr=0.3, weights=None):
    """Логистическая регрессия с нормировкой признаков и балансом классов (брак встречается редко).
    weights — вес примера (искусственные весят меньше настоящих)."""
    import numpy as np
    X, y = np.asarray(X, float), np.asarray(y, float)
    wt = np.ones(len(y)) if weights is None else np.asarray(weights, float)
    mu, sd = X.mean(0), X.std(0)
    sd[sd < 1e-9] = 1.0
    Z = (X - mu) / sd
    pos, neg = (wt * y).sum(), (wt * (1 - y)).sum()
    sw = wt * np.where(y == 1, wt.sum() / (2 * max(pos, 1e-6)), wt.sum() / (2 * max(neg, 1e-6)))
    w, b = np.zeros(Z.shape[1]), 0.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Z @ w + b, -30, 30)))
        g = (p - y) * sw
        w -= lr * (Z.T @ g / len(y) + l2 * w / len(y))
        b -= lr * g.mean()
    return {"mu": mu.tolist(), "sd": sd.tolist(), "w": w.tolist(), "b": float(b)}


def _prob(m, x):
    import numpy as np
    z = (np.asarray(x, float) - np.asarray(m["mu"])) / np.asarray(m["sd"])
    return float(1 / (1 + math.exp(-max(-30, min(30, float(z @ np.asarray(m["w"]) + m["b"]))))))


class Learner:
    """Набор размеченных примеров и модели (по одной на вид проверки). Потокобезопасен."""

    def __init__(self, root):
        self.root = root
        self.lock = threading.RLock()
        self._samples = {}
        self._models = {}
        self._warm_attempted = set()
        self._shared = False         # False — ещё не читали файл общей модели

    # ---- хранение ----
    def _dir(self, kind):
        return os.path.join(self.root, kind)

    def _samples_path(self, kind):
        return os.path.join(self._dir(kind), "samples.jsonl")

    def samples(self, kind):
        with self.lock:
            if kind not in self._samples:
                rows = {}
                try:
                    with open(self._samples_path(kind), encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                r = json.loads(line)
                                rows[r["key"]] = r                     # последняя оценка — главная
                except (OSError, ValueError):
                    pass
                self._samples[kind] = rows
            return self._samples[kind]

    def labeled_keys(self, kind):
        return set(self.samples(kind))

    def add(self, kind, key, images, feats, good, meta=None, retrain=True):
        """Ответ оператора: копирует снимки в набор, дописывает пример, переобучает модель
        (retrain=False — пачкой: переобучить один раз в конце)."""
        with self.lock:
            d = os.path.join(self._dir(kind), "img")
            os.makedirs(d, exist_ok=True)
            sid = datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
            stored = []
            for i, p in enumerate(images):
                dst = os.path.join(d, f"{sid}_{i}{os.path.splitext(p)[1] or '.jpg'}")
                try:
                    shutil.copy2(p, dst)
                    stored.append(os.path.relpath(dst, self._dir(kind)))
                except OSError:
                    pass
            row = {"key": key, "id": sid, "time": datetime.now().isoformat(timespec="seconds"),
                   "good": bool(good), "features": feats, "fv": FEATURE_VERSION[kind],
                   # переоценка уже известного снимка (в т. ч. пришедшего с другой копии) —
                   # тот же пример, иначе на сервере появился бы дубль
                   "origin": (self.samples(kind).get(key) or {}).get("origin") or f"{self.copy_id()}|{key}",
                   "labeled_on": self.copy_id(),
                   "images": stored, "source": list(images),
                   **(meta or {})}
            with open(self._samples_path(kind), "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.samples(kind)[key] = row
            if retrain:
                self.retrain(kind)
            return row

    # ---- модель ----
    def _model_path(self, kind):
        return os.path.join(self._dir(kind), "model.json")

    def _rewrite(self, kind):
        """Переписать файл примеров (после пересчёта признаков / удаления искусственных)."""
        path = self._samples_path(kind)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for r in self.samples(kind).values():
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, path)

    def refresh_features(self, kind):
        """Признаки старой версии пересчитываются по копиям снимков в наборе — разметка не теряется."""
        ver = FEATURE_VERSION[kind]
        changed = 0
        with self.lock:
            for r in self.samples(kind).values():
                if r.get("fv", 1) == ver:
                    continue
                imgs = [os.path.join(self._dir(kind), p) for p in r.get("images", [])]
                if not imgs or not all(os.path.exists(p) for p in imgs):
                    continue
                try:
                    r["features"] = features(kind, imgs, r.get("extra") or {})
                    r["fv"] = ver
                    changed += 1
                except Exception:
                    pass
            if changed:
                try:
                    self._rewrite(kind)
                except OSError:
                    pass
        return changed

    def retrain(self, kind):
        with self.lock:
            self.refresh_features(kind)
            all_rows = list(self.samples(kind).values())
            ver = FEATURE_VERSION[kind]
            cur = [r for r in all_rows if r.get("fv", 1) == ver] or all_rows
            names = sorted(cur[0]["features"]) if cur else []
            rows = [r for r in all_rows if sorted(r["features"]) == names]   # набор признаков мог смениться
            y = [1 if r["good"] else 0 for r in rows]
            syn = [r.get("by") == "synthetic" for r in rows]
            n_good = sum(1 for t, s in zip(y, syn) if t and not s)
            n_bad = sum(1 for t, s in zip(y, syn) if not t and not s)
            n_syn = sum(syn)
            # искусственный брак помогает, но решать сама модель начинает, только когда есть
            # и настоящий брак, или искусственного много (для зума настоящий брак — редкость)
            bad_ok = n_bad >= MIN_BAD or (n_bad + n_syn >= 3 * MIN_BAD and n_syn)
            m = {"kind": kind, "fv": ver, "names": names, "n_good": n_good, "n_bad": n_bad, "n_syn": n_syn,
                 "ready": n_good >= MIN_GOOD and bool(bad_ok), "trained": datetime.now().isoformat(timespec="seconds")}
            if 0 < sum(y) < len(y):
                X = [[r["features"][k] for k in names] for r in rows]
                wts = [SYN_WEIGHT if s else 1.0 for s in syn]
                m.update(_train(X, y, weights=wts))
                m["accuracy"] = self._loo_accuracy(X, y, syn)
                m["guard"] = self._guard_ranges(kind, rows)
                net = self._train_net(kind, rows)
                if net:
                    m["net"] = net
            self._models[kind] = m
            try:
                # без отступов: с ними json пишет медленным путём, а в модели сети ~125 тыс. чисел (было 19 с)
                with open(self._model_path(kind), "w", encoding="utf-8") as f:
                    json.dump(m, f, ensure_ascii=False)
            except OSError:
                pass
            return m

    @staticmethod
    def _loo_accuracy(X, y, syn=None, limit=150):
        """Точность «по одному отложенному примеру» — честная оценка на малом наборе.
        Проверяется только на настоящих примерах (искусственные лишь участвуют в обучении)."""
        syn = syn or [False] * len(y)
        real = [i for i in range(len(y)) if not syn[i]]
        if len(real) > limit or min(sum(y), len(y) - sum(y)) < 2 or not real:
            return None
        wts = [SYN_WEIGHT if s else 1.0 for s in syn]
        hits = 0
        for i in real:
            keep = [j for j in range(len(y)) if j != i]
            if len({y[j] for j in keep}) < 2:
                continue
            m = _train([X[j] for j in keep], [y[j] for j in keep], iters=800, weights=[wts[j] for j in keep])
            hits += (_prob(m, X[i]) >= 0.5) == bool(y[i])
        return hits / len(real)

    @staticmethod
    def _guard_ranges(kind, rows):
        """Диапазон «опасных» признаков у настоящих хороших примеров: снимок за его пределами
        модель одна не пропускает (вдруг это брак, какого она ещё не видела — например, лёгкая рябь)."""
        out = {}
        good = [r["features"] for r in rows if r["good"] and r.get("by") != "synthetic"]
        for k, direction in GUARD.get(kind, {}).items():
            vals = sorted(f[k] for f in good if k in f)
            if len(vals) < MIN_GOOD:
                continue
            lo, hi = vals[0], vals[-1]
            span = max(hi - lo, 1e-6)
            out[k] = [direction, lo - 0.15 * span, hi + 0.15 * span]
        return out

    def unfamiliar(self, kind, feats):
        """Что в снимке необычно по сравнению со всеми хорошими примерами (список строк)."""
        m = self.model(kind)
        res = []
        for k, (direction, lo, hi) in (m.get("guard") or {}).items():
            v = feats.get(k)
            if v is None:
                continue
            if (direction > 0 and v > hi) or (direction < 0 and v < lo):
                res.append(GUARD_TEXT.get(k, k))
        return res

    # ---- искусственные примеры брака ----
    def add_synthetic(self, kind, limit=40):
        """Делает из настоящих хороших примеров заведомо бракованные:
        тепловизор — к хорошему кадру подмешивается рябь бракованной камеры, ослабленная до
                     10…30% (так модель учится видеть ЛЁГКУЮ рябь, которой нет в настоящих браках);
        зум        — «после» размыто (не навёлся фокус), «приближение» = «до» (зум не сработал),
                     «приближение» размыто, «после» = «приближение» (не вернулся).
        Возвращает число добавленных примеров."""
        import cv2
        import numpy as np
        with self.lock:
            self.refresh_features(kind)
            rows = list(self.samples(kind).values())
            good = [r for r in rows if r["good"] and r.get("by") != "synthetic"]
            done = {r["key"] for r in rows if r.get("by") == "synthetic"}
            d = os.path.join(self._dir(kind), "img")
            os.makedirs(d, exist_ok=True)

            def read(rel):
                p = os.path.join(self._dir(kind), rel)
                return cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)

            def write(img, name):
                p = os.path.join(d, name)
                ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
                if not ok:
                    raise OSError("снимок не записан")
                buf.tofile(p)
                return p

            rng = np.random.default_rng(len(rows))
            added = 0
            if kind == "thermal":
                noise = self._ripple_pattern(rows)
                if noise is None:
                    return 0
                variants = [(f"rip{int(k * 100)}", k) for k in (0.10, 0.18, 0.30)]
            else:
                variants = [("blur_out", None), ("no_zoom", None), ("blur_in", None), ("no_return", None)]
            for r in good[:limit]:
                for tag, k in variants:
                    key = f"synthetic:{r['id']}:{tag}"
                    if key in done:
                        continue
                    try:
                        sid = f"syn_{r['id']}_{tag}"
                        if kind == "thermal":
                            img = read(r["images"][0]).astype(np.float32)
                            n = noise
                            if n.shape[:2] != img.shape[:2]:
                                n = cv2.resize(n, (img.shape[1], img.shape[0]))
                            # сдвиг узора — чтобы примеры не были одинаковыми
                            n = np.roll(n, (int(rng.integers(0, n.shape[0])), int(rng.integers(0, n.shape[1]))), (0, 1))
                            out = np.clip(img + k * n[..., None], 0, 255).astype(np.uint8)
                            paths = [write(out, sid + "_0.jpg")]
                            extra = {}
                        else:
                            b, i_, o = (read(p) for p in r["images"][:3])
                            z = list((r.get("extra") or {}).get("z") or [])
                            if tag == "blur_out":
                                o = cv2.GaussianBlur(o, (0, 0), 3)
                            elif tag == "blur_in":
                                i_ = cv2.GaussianBlur(i_, (0, 0), 3)
                            elif tag == "no_zoom":
                                i_ = b.copy()
                                z = [z[0]] * 3 if len(z) == 3 else z
                            elif tag == "no_return":
                                o = i_.copy()
                                z = [z[0], z[1], z[1]] if len(z) == 3 else z
                            paths = [write(x, f"{sid}_{j}.jpg") for j, x in enumerate((b, i_, o))]
                            extra = {"z": z, "problems": (r.get("extra") or {}).get("problems", 0)}
                        feats = features(kind, paths, extra)
                    except Exception:
                        continue
                    row = {"key": key, "id": sid, "time": datetime.now().isoformat(timespec="seconds"),
                           "good": False, "features": feats, "fv": FEATURE_VERSION[kind],
                           "images": [os.path.relpath(p, self._dir(kind)) for p in paths],
                           "by": "synthetic", "variant": tag, "base": r["id"], "extra": extra}
                    with open(self._samples_path(kind), "a", encoding="utf-8") as f:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    self.samples(kind)[key] = row
                    added += 1
            if added:
                self.retrain(kind)
            return added

    def _ripple_pattern(self, rows):
        """Узор ряби (без сцены) с самого шумного настоящего брака; если брака нет — зерно."""
        import cv2
        import numpy as np
        bad = [r for r in rows if not r["good"] and r.get("by") != "synthetic" and r.get("images")]
        bad.sort(key=lambda r: -r["features"].get("noisy_15", 0))
        for r in bad:
            p = os.path.join(self._dir("thermal"), r["images"][0])
            g = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_GRAYSCALE) if os.path.exists(p) else None
            if g is not None:
                g = g.astype(np.float32)
                n = g - cv2.GaussianBlur(g, (0, 0), 3)
                return n * (57.0 / max(float(n.std()), 1e-6))      # нормировка к «сильной» ряби
        rng = np.random.default_rng(1)
        n = cv2.GaussianBlur(rng.normal(0, 1, (1024, 1280)).astype(np.float32), (0, 0), 0.7)
        return n * (57.0 / float(n.std()))

    def remove_synthetic(self, kind):
        with self.lock:
            rows = self.samples(kind)
            gone = [k for k, r in rows.items() if r.get("by") == "synthetic"]
            for k in gone:
                for p in rows[k].get("images", []):
                    try:
                        os.remove(os.path.join(self._dir(kind), p))
                    except OSError:
                        pass
                del rows[k]
            if gone:
                self._rewrite(kind)
                self.retrain(kind)
            return len(gone)

    # ---- обмен обучением между копиями программы ----
    def copy_id(self):
        """Постоянный номер этой копии программы. Привязан к компьютеру: если папку программы
        скопировали на другой ПК, там появится свой номер (иначе примеры двух ПК смешались бы).
        При появлении номера всем примерам без «происхождения» оно проставляется."""
        p = os.path.join(self.root, "copy_id.txt")
        pc = os.environ.get("COMPUTERNAME", "")
        with self.lock:
            try:
                with open(p, encoding="utf-8") as f:
                    v, _, owner = f.read().strip().partition(" ")
                if v and (not owner or owner == pc):
                    return v
            except OSError:
                pass
            v = uuid.uuid4().hex[:12]
            os.makedirs(self.root, exist_ok=True)
            for kind in KINDS:                       # свои примеры — навсегда «от этой копии»
                rows = self.samples(kind)
                stamped = False
                for r in rows.values():
                    if not r.get("origin"):
                        r["origin"] = f"{v}|{r['key']}"
                        stamped = True
                if stamped:
                    try:
                        self._rewrite(kind)
                    except OSError:
                        pass
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"{v} {pc}")
            return v

    def _origin(self, r):
        """Откуда пример: «копия|ключ». Один и тот же снимок на всех копиях — один пример."""
        return r.get("origin") or f"{self.copy_id()}|{r['key']}"

    def own_rows(self, kind):
        """Настоящие примеры, размеченные на ЭТОЙ копии (их она выкладывает на сервер)."""
        me = self.copy_id() + "|"
        mine = self.copy_id()
        return [dict(r, origin=self._origin(r)) for r in list(self.samples(kind).values())
                if r.get("by") != "synthetic"
                and (r.get("labeled_on") == mine or (not r.get("labeled_on") and self._origin(r).startswith(me)))]

    def merge_rows(self, kind, rows, fetch, source_id="?"):
        """Добавляет чужие примеры. fetch(rel, dst) кладёт снимок rel в файл dst (True — удалось).
        Уже имеющиеся пропускаются; переоценённые позже — обновляются. Снимки качаются вне
        блокировки (прошивка в это время не ждёт). Возвращает (добавлено, обновлено)."""
        plan = []
        with self.lock:
            local = self.samples(kind)
            by_origin = {self._origin(r): k for k, r in local.items()}
            me = self.copy_id() + "|"
            for r in rows:
                r = dict(r)
                origin = r.get("origin") or f"{source_id}|{r['key']}"
                r["origin"] = origin
                old_key = by_origin.get(origin)
                if old_key is not None:
                    old = local[old_key]
                    if r.get("time", "") <= old.get("time", "") or r.get("id") == old.get("id"):
                        continue                              # у нас та же или более свежая оценка
                    key = old_key
                else:
                    key = r["key"] if origin.startswith(me) else f"import:{origin}"
                plan.append((key, old_key, r))
        ready = []
        for key, old_key, r in plan:
            ok = True
            for rel in r.get("images", []):
                base = os.path.abspath(self._dir(kind))
                dst = os.path.abspath(os.path.join(base, rel))
                if os.path.commonpath([base, dst]) != base:      # имя с сервера выводит за папку примеров
                    ok = False
                    continue
                if not os.path.exists(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    try:
                        ok = bool(fetch(rel, dst)) and ok
                    except Exception:
                        ok = False
            if ok:
                ready.append((key, old_key, r))
        added = updated = 0
        with self.lock:
            local = self.samples(kind)
            for key, old_key, r in ready:
                r["key"] = key
                local[key] = r
                if old_key is None:
                    added += 1
                else:
                    updated += 1
            if added or updated:
                self._rewrite(kind)
                self.retrain(kind)
        return added, updated

    def export_zip(self, path, version=""):
        """Все примеры (со снимками) в один zip — перенести на другую копию."""
        import zipfile
        counts = {}
        with self.lock, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for kind in KINDS:
                rows = list(self.samples(kind).values())
                lines = []
                for r in rows:
                    r = dict(r, origin=self._origin(r))
                    for rel in r.get("images", []):
                        src = os.path.join(self._dir(kind), rel)
                        if os.path.exists(src):
                            z.write(src, f"{kind}/{rel.replace(os.sep, '/')}")
                    lines.append(json.dumps(r, ensure_ascii=False))
                z.writestr(f"{kind}/samples.jsonl", "\n".join(lines) + ("\n" if lines else ""))
                counts[kind] = len(rows)
            z.writestr("manifest.json", json.dumps({
                "format": 1, "copy_id": self.copy_id(), "computer": os.environ.get("COMPUTERNAME", ""),
                "version": version, "time": datetime.now().isoformat(timespec="seconds"), "counts": counts,
            }, ensure_ascii=False, indent=1))
        return counts

    def import_zip(self, path):
        """Добавляет примеры из zip другой копии. Возвращает {kind: (добавлено, обновлено)}, манифест."""
        import zipfile
        res = {}
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            try:
                man = json.loads(z.read("manifest.json").decode("utf-8"))
            except (KeyError, ValueError):
                raise ValueError("Это не файл обучения Camera Flasher (нет manifest.json)")
            for kind in KINDS:
                name = f"{kind}/samples.jsonl"
                if name not in names:
                    res[kind] = (0, 0)
                    continue
                rows = [json.loads(x) for x in z.read(name).decode("utf-8").splitlines() if x.strip()]

                def fetch(rel, dst, kind=kind):
                    arc = f"{kind}/{rel.replace(os.sep, '/')}"
                    if arc not in names:
                        return False
                    with z.open(arc) as src, open(dst, "wb") as out:
                        shutil.copyfileobj(src, out)
                    return True
                res[kind] = self.merge_rows(kind, rows, fetch, man.get("copy_id", "?"))
        return res, man

    # ---- общая модель с сервера ----
    def _shared_path(self):
        return os.path.join(self.root, "shared_model.json")

    def shared(self):
        """Общая модель от тренера (или None, если её нет — тогда работает своя)."""
        with self.lock:
            if self._shared is False:
                try:
                    with open(self._shared_path(), encoding="utf-8") as f:
                        self._shared = json.load(f)
                except (OSError, ValueError):
                    self._shared = None
            return self._shared

    def set_shared(self, data):
        """Принять общую модель (data=None — отказаться от неё, например на тренере)."""
        with self.lock:
            if data is None:
                try:
                    os.remove(self._shared_path())
                except OSError:
                    pass
            else:
                os.makedirs(self.root, exist_ok=True)
                tmp = self._shared_path() + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                os.replace(tmp, self._shared_path())
            self._shared = data

    def own_model(self, kind):
        """Модель, обученная на примерах этой копии (тренер публикует именно её)."""
        with self.lock:
            if kind not in self._models:
                try:
                    with open(self._model_path(kind), encoding="utf-8") as f:
                        m = json.load(f)
                    if m.get("fv", 1) != FEATURE_VERSION[kind] and self.samples(kind):
                        m = self.retrain(kind)                   # признаки сменились — переобучить
                    self._models[kind] = m
                except (OSError, ValueError):
                    self._models[kind] = self.retrain(kind) if self.samples(kind) else \
                        {"kind": kind, "n_good": 0, "n_bad": 0, "ready": False}
            return self._models[kind]

    def model(self, kind):
        """Модель, по которой решаем: общая с сервера (если есть и подходит), иначе своя."""
        sh = self.shared()
        m = (sh or {}).get("models", {}).get(kind)
        if m and m.get("fv", 1) == FEATURE_VERSION[kind] and "w" in m:
            return dict(m, shared=True, shared_time=sh.get("time"), shared_by=sh.get("computer"))
        return self.own_model(kind)

    # ---- вторая модель: нейросеть (см. neural.py) ----
    def _train_net(self, kind, rows):
        """Обучить сеть на тех же примерах. None — сети нет (файл модели, вид проверки) или мало примеров."""
        from . import neural
        if kind not in neural.KINDS or len(rows) < 10:
            return None
        try:
            vecs, used = neural.vectors_for(kind, self._dir(kind), rows)
            y = [1 if r["good"] else 0 for r in used]
            if len(used) < 10 or not 0 < sum(y) < len(y):
                return None
            wts = [SYN_WEIGHT if r.get("by") == "synthetic" else 1.0 for r in used]
            net = neural.train(vecs, y, wts)
            net.update(n=len(used), trained=datetime.now().isoformat(timespec="seconds"))
            return net
        except Exception:                                # noqa: BLE001 — сеть не должна мешать основной
            return None

    def warm_net(self, kind="thermal"):
        """Для старой модели без сети досчитать признаки при первом запросе оценки."""
        from . import neural
        if kind not in neural.KINDS or len(self.samples(kind)) < 10:
            return False
        if "net" in self.own_model(kind) or not neural.available():
            return False
        neural.vectors_for(kind, self._dir(kind), list(self.samples(kind).values()))   # долго — без блокировки
        return "net" in self.retrain(kind)

    def predict_net(self, kind, images):
        """Вероятность «хорошо» по нейросети или None (сети нет / не обучена / снимок не прочитан)."""
        from . import neural
        try:
            model = self.model(kind)
            if "net" not in model and not model.get("shared") and "w" in model:
                # У старых наборов часть фото может отсутствовать: не повторяем
                # дорогое восстановление при каждой оценке. Новые метки обучаются в add().
                with self.lock:
                    if kind in self._warm_attempted:
                        return None
                    self._warm_attempted.add(kind)
                if self.warm_net(kind):
                    model = self.model(kind)
            m = model.get("net")
            if not m or kind not in neural.KINDS or not neural.available():
                return None
            return neural.prob(m, neural.vector(kind, images))
        except Exception:                                # noqa: BLE001
            return None

    def predict(self, kind, feats):
        """Вероятность «всё хорошо» 0..1 или None, если модели ещё нет."""
        m = self.model(kind)
        if "w" not in m or sorted(feats) != m["names"]:
            return None
        return _prob(m, [feats[k] for k in m["names"]])

    def stats(self, kind):
        m = self.model(kind)
        out = {k: m.get(k) for k in ("n_good", "n_bad", "n_syn", "ready", "accuracy", "trained",
                                     "shared", "shared_time", "shared_by")}
        out["net"] = "net" in m
        return out

    # ---- очистка старых журналов ----
    def cleanable_logs(self, logs_dir, days=7, now=None):
        """Снимки (.jpg) старых сессий, которые можно удалить: сессия старше days дней и все
        её снимки для обучения уже размечены (копии лежат в наборе). journal.log и паспорта
        камер (.txt) не трогаются. Возвращает (список файлов, байт, сессий пропущено из-за
        неразмеченных снимков)."""
        import time as _time
        now = now or _time.time()
        limit = now - days * 86400
        pending = {os.path.normcase(os.path.dirname(key if kind == "thermal" else images[0]))
                   for kind, key, images, _, _ in self.scan_logs(logs_dir)}
        files, size, skipped = [], 0, 0
        try:
            sessions = os.listdir(logs_dir)
        except OSError:
            return [], 0, 0
        for name in sessions:
            sdir = os.path.join(logs_dir, name)
            if not os.path.isdir(sdir):
                continue
            try:
                t = datetime.strptime(name[:19], "%Y-%m-%d_%H-%M-%S").timestamp()
            except ValueError:
                t = None
            if name == "manual":
                t = None                              # ручные снимки — по дате каждого файла
            elif t is None or t > limit:
                continue
            found, blocked = [], False
            for root, _, fs in os.walk(sdir):
                if os.path.normcase(root) in pending:
                    blocked = True
                    break
                for f in fs:
                    if f.lower().endswith(".jpg"):
                        p = os.path.join(root, f)
                        try:
                            st = os.stat(p)
                        except OSError:
                            continue
                        if t is None and st.st_mtime > limit:
                            continue
                        found.append((p, st.st_size))
            if blocked:
                skipped += 1
                continue
            files += [p for p, _ in found]
            size += sum(n for _, n in found)
        return files, size, skipped

    # ---- разметка старых снимков из журналов ----
    def scan_logs(self, logs_dir):
        """Неразмеченные снимки в папках журналов: список (kind, key, images, extra, где)."""
        found = []
        done = {k: self.labeled_keys(k) for k in KINDS}
        for root, _, files in os.walk(logs_dir):
            fs = set(files)
            if "journal.log" not in fs and "journal.zip" not in fs:
                continue
            where = os.path.relpath(root, logs_dir)
            for name in THERMAL_NAMES:
                p = os.path.normpath(os.path.join(root, name))
                if name in fs and p not in done["thermal"]:
                    found.append(("thermal", p, [p], {}, where))
            tags = [m.group(1) for f in sorted(fs) if (m := ZOOM_RE.match(f))]
            zlog = _zoom_values(os.path.join(root, "journal.log")) if tags else []
            for i, tag in enumerate(tags):
                imgs = [os.path.normpath(os.path.join(root, f"zoom_{tag}_{k}.jpg")) for k in ("before", "in", "out")]
                if all(os.path.basename(x) in fs for x in imgs) and imgs[0] not in done["zoom"]:
                    z = zlog[i] if len(zlog) == len(tags) else None
                    found.append(("zoom", imgs[0], imgs, {"z": z}, where))
        # проверки считывателя без оценки, принятые тренером с сервера (папка набора checks)
        cdir = os.path.join(self.root, CHECKS_DIR)
        for root, _, files in os.walk(cdir):
            if "thermal.jpg" in files:
                p = os.path.normpath(os.path.join(root, "thermal.jpg"))
                if p not in done["thermal"]:
                    found.append(("thermal", p, [p], {}, "проверка " + os.path.relpath(root, cdir)))
        return found


def _zoom_values(journal):
    out = []
    try:
        with open_journal(journal) as f:
            for line in f:
                m = ZOOM_LOG_RE.search(line)
                if m:
                    vals = []
                    for v in m.groups():
                        try:
                            vals.append(float(v))
                        except ValueError:
                            vals.append(None)
                    out.append(vals)
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError):
        pass
    return out


_LEARNERS = {}
_LEARNERS_LOCK = threading.Lock()


def get(root):
    """Один Learner на папку набора (интерфейс и конвейер видят одни и те же данные)."""
    root = os.path.normpath(root)
    with _LEARNERS_LOCK:
        if root not in _LEARNERS:
            _LEARNERS[root] = Learner(root)
        return _LEARNERS[root]
