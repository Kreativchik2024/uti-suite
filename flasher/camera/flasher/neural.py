"""
Вторая модель проверки тепловизора — нейросеть (MobileNetV2, ONNX, запускается через OpenCV dnn;
отдельные библиотеки не нужны, видеокарта не нужна, ~0,1 с на снимок).

Сеть предобучена на обычных фотографиях и сама ничего о камерах не знает: она превращает снимок
в 3840 чисел — что на нём «видно» (общий кадр + 9 кусков кадра в ИСХОДНОМ разрешении, чтобы
не терялась мелкая рябь). Решение «хорошо / брак» по этим числам учится на тех же оценках
оператора, что и основная модель: сжатие до 32 главных компонент + логистическая регрессия.

Признаки сети для примеров набора считаются по сохранённым копиям снимков и хранятся в
net_cache.npz рядом с примерами (в samples.jsonl их нет — формат обмена между копиями не меняется).
Обученная модель — поле "net" в model.json (и в общей модели от тренера).

Сравнение на 147 настоящих оценках (10-кратная проверка): основная модель — 0 ошибок, сеть — 2;
вместе (сама решают только когда согласны) — 0 пропущенного брака при той же доле решений «сама».
Польза сети — страховка от брака нового вида, которого признаки основной модели не видят.

Дневная камера (зум, 3 снимка: до / приближение / после) — с 2026-11-25: каждый снимок целиком + центр
224×224 без уменьшения (резкость) → 7680 чисел. Проверка на 305 настоящих оценках (261 хороших, 44 брака,
10-кратная): основная — пропущен 1 брак, сама решила 86%; сеть — 0, 95%; вместе — 0 пропущенного брака, 79%.
"""

import os
import sys
import threading

MODEL_NAME = "mobilenetv2-12.onnx"
LAYER = "onnx_node!GlobalAveragePool_97"           # 1280 признаков перед классификатором ImageNet
PCA_K = 32
L2 = 0.3
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
KINDS = ("thermal", "zoom")                        # тепловизор и дневная камера (снимки цикла зума)

_net = None
_net_err = None
_lock = threading.Lock()


def model_path():
    from .settings import app_dir
    base = getattr(sys, "_MEIPASS", app_dir())     # в сборке — папка _internal
    return os.path.join(base, "assets", "models", MODEL_NAME)


def _load():
    global _net, _net_err
    with _lock:
        if _net is None and _net_err is None:
            try:
                import cv2
                p = model_path()
                if not os.path.exists(p):
                    raise FileNotFoundError(p)
                _net = cv2.dnn.readNetFromONNX(p, engine=cv2.dnn.ENGINE_CLASSIC)
            except Exception as e:                  # noqa: BLE001 — нет файла / старый OpenCV
                _net_err = f"{type(e).__name__}: {e}"
        return _net


def available():
    return _load() is not None


def error():
    _load()
    return _net_err


def _embed(img):
    import cv2
    import numpy as np
    x = cv2.resize(img, (224, 224), interpolation=cv2.INTER_AREA)[:, :, ::-1].astype(np.float32) / 255.0
    x = ((x - np.array(MEAN, np.float32)) / np.array(STD, np.float32)).transpose(2, 0, 1)[None]
    net = _load()
    with _lock:                                    # сеть OpenCV не потокобезопасна
        net.setInput(np.ascontiguousarray(x, np.float32))
        return net.forward(LAYER).reshape(-1).astype(np.float32)


def thermal_vector(path):
    """3840 чисел: общий кадр + среднее и максимум по 9 кускам 224×224 без уменьшения."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)   # кириллица в пути
    if img is None:
        raise ValueError(f"Не читается снимок: {path}")
    h, w = img.shape[:2]
    tiles = []
    for fy in (0.25, 0.5, 0.75):
        for fx in (0.25, 0.5, 0.75):
            cy, cx = int(h * fy), int(w * fx)
            t = img[max(0, cy - 112): cy + 112, max(0, cx - 112): cx + 112]
            if t.shape[:2] == (224, 224):
                tiles.append(_embed(t))
    if not tiles:                                  # кадр меньше 224 — только общий
        tiles = [_embed(img)]
    tiles = np.stack(tiles)
    return np.concatenate([_embed(img), tiles.mean(0), tiles.max(0)])


def _read(path):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)   # кириллица в пути
    if img is None:
        raise ValueError(f"Не читается снимок: {path}")
    return img


def zoom_vector(paths):
    """Дневная камера: 3 снимка цикла зума (до / приближение / после) — каждый целиком (что в кадре,
    приблизился ли) + центр 224×224 без уменьшения (резкость, фокус): 6 × 1280 = 7680 чисел."""
    import numpy as np
    if len(paths) != 3:
        raise ValueError(f"зум: нужно 3 снимка, а не {len(paths)}")
    out = []
    for p in paths:
        img = _read(p)
        h, w = img.shape[:2]
        cy, cx = h // 2, w // 2
        out += [_embed(img), _embed(img[max(0, cy - 112): cy + 112, max(0, cx - 112): cx + 112])]
    return np.concatenate(out)


def vector(kind, images):
    if kind == "thermal":
        return thermal_vector(images[0])
    if kind == "zoom":
        return zoom_vector(list(images))
    raise ValueError(kind)


# ---------- кэш признаков сети для примеров набора ----------
class Cache:
    """{id примера: вектор} в <набор>/<вид>/net_cache.npz."""

    def __init__(self, kind_dir):
        self.path = os.path.join(kind_dir, "net_cache.npz")
        self.data = None

    def load(self):
        if self.data is None:
            import numpy as np
            self.data = {}
            try:
                with np.load(self.path) as z:
                    self.data = {k: z[k] for k in z.files}
            except (OSError, ValueError):
                pass
        return self.data

    def save(self):
        import numpy as np
        tmp = self.path + ".tmp.npz"
        np.savez(tmp, **self.data)
        os.replace(tmp, self.path)


def vectors_for(kind, kind_dir, rows):
    """Векторы для примеров (по сохранённым копиям снимков); недостающие досчитываются.
    Возвращает (векторы, строки) — только для примеров, у которых снимки есть."""
    cache = Cache(kind_dir)
    data = cache.load()
    out, used, added = [], [], 0
    for r in rows:
        rid = r.get("id")
        if not rid:
            continue
        v = data.get(rid)
        if v is None:
            imgs = [os.path.join(kind_dir, p) for p in r.get("images", [])]
            if not imgs or not all(os.path.exists(p) for p in imgs):
                continue
            try:
                v = vector(kind, imgs)
            except Exception:                      # noqa: BLE001 — битый снимок
                continue
            data[rid] = v
            added += 1
        out.append(v)
        used.append(r)
    if added:
        try:
            cache.save()
        except OSError:
            pass
    return out, used


# ---------- модель ----------
def train(X, y, weights):
    """PCA до 32 компонент + логистическая регрессия (та же, что у основной модели)."""
    import numpy as np
    from .learn import _train
    X = np.asarray(X, np.float64)
    mu = X.mean(0)
    _, _, vt = np.linalg.svd(X - mu, full_matrices=False)
    comps = vt[:PCA_K]
    Z = (X - mu) @ comps.T
    m = _train(Z.tolist(), list(y), l2=L2, iters=1500, weights=list(weights))
    return {"pca_mu": [round(float(v), 6) for v in mu],
            "pca": [[round(float(v), 6) for v in row] for row in comps], **m}


def prob(m, v):
    import numpy as np
    from .learn import _prob
    z = (np.asarray(v, np.float64) - np.asarray(m["pca_mu"])) @ np.asarray(m["pca"]).T
    return _prob(m, z)
