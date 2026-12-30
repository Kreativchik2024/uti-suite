"""Анализ снимков: резкость, отличие кадров, поиск стрелки (проверка «картинка не перевёрнута»)."""


def image_metrics(path):
    """(резкость, уменьшенная серая картинка) — резкость = дисперсия лапласиана."""
    import numpy as np
    from PIL import Image
    img = Image.open(path).convert("L")
    w, h = img.size
    g = np.asarray(img.resize((960, int(960 * h / w))), dtype=np.float32)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    thumb = np.asarray(img.resize((64, 36)), dtype=np.float32)
    return float(lap.var()), thumb


def image_diff(a, b):
    """Насколько отличаются две картинки, 0..1 (по уменьшенным копиям)."""
    import numpy as np
    return float(np.abs(a - b).mean() / 255)


def detect_arrow(path, debug_path=None):
    """Ищет на снимке стрелку (тёмную или красную на светлом листе) и определяет, куда она
    указывает. dict(angle=градусы, 0 = вверх, по часовой; up=bool; score) или None."""
    import cv2
    import numpy as np

    # cv2.imread/imwrite на Windows не понимают кириллицу в пути — читаем/пишем через numpy
    try:
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None
    if img is None:
        return None
    scale = 960 / img.shape[1]
    img = cv2.resize(img, (960, int(img.shape[0] * scale)))
    h, w = img.shape[:2]
    gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    red = cv2.inRange(hsv, (0, 90, 60), (10, 255, 255)) | cv2.inRange(hsv, (165, 90, 60), (180, 255, 255))
    adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 51, 15)
    # просто тёмное: стрелка маркером/ручкой. Несколько порогов — серые надписи под стрелкой
    # на одном пороге склеиваются с древком, на более строгом — нет.
    markers = [((gray < thr).astype(np.uint8) * 255, 0) for thr in (60, 80, 100)]

    best = None
    # для маркера без «закрытия»: иначе древко склеивается с надписями под ним
    for mask, close in [(red, 7), (adaptive, 7)] + markers:
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        if close:
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((close, close), np.uint8))
        # RETR_LIST: край листа на тёмном фоне даёт «рамку», стрелка внутри — вложенный контур
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area = cv2.contourArea(c)
            x, y, bw, bh = cv2.boundingRect(c)
            if max(bw, bh) < 0.08 * h or area < 0.0005 * w * h or area > 0.5 * w * h:
                continue
            if x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:
                continue                              # обрезана краем кадра
            hull_area = cv2.contourArea(cv2.convexHull(c))
            solidity = area / hull_area if hull_area else 0
            if not 0.12 <= solidity <= 0.9 or not _on_light_background(gray, c):
                continue
            if 0.45 <= solidity <= 0.9:               # закрашенная стрелка
                shoulders = _deep_defects(c, area)
                if len(shoulders) != 2:               # ровно две выемки — плечи наконечника
                    continue
                res = _arrow_direction(c, (h, w), shoulders)
            elif 0.12 <= solidity < 0.45:             # стрелка-линия: древко + «галочка»
                res = _arrow_direction(c, (h, w), line=True)
            else:
                continue
            # стрелка для проверки стоит вертикально: вверх (норма) или вниз (перевёрнуто);
            # «боком» — не она (мышь, провод, складка)
            if res and min(res["angle"], 360 - res["angle"], abs(180 - res["angle"])) > 35:
                continue
            # лучший кандидат — с самым выраженным наконечником (площадь — лишь при равенстве)
            if res and (best is None or (round(res["score"], 1), area) > (round(best["score"], 1), best["area"])):
                res["area"], res["contour"] = area, c
                best = res
    if not best:
        return None
    if debug_path:
        dbg = img.copy()
        cv2.drawContours(dbg, [best["contour"]], -1, (0, 255, 0), 3)
        cx, cy = best["center"]
        dx, dy = best["vector"]
        cv2.arrowedLine(dbg, (int(cx - dx * 60), int(cy - dy * 60)), (int(cx + dx * 60), int(cy + dy * 60)),
                        (0, 200, 0) if best["up"] else (0, 0, 255), 4, tipLength=0.4)
        ok, buf = cv2.imencode(".jpg", dbg)
        if ok:
            buf.tofile(debug_path)
    return {k: best[k] for k in ("angle", "up", "score")}


def _on_light_background(gray, contour):
    """Стрелка нарисована на светлом (лист, этикетка): фон вокруг светлый, фигура заметно темнее.
    Складки ткани, провода, тени — окружены тёмным и отсекаются."""
    import cv2
    import numpy as np
    x, y, bw, bh = cv2.boundingRect(contour)
    pad = 12
    x0, y0 = max(x - pad, 0), max(y - pad, 0)
    x1, y1 = min(x + bw + pad, gray.shape[1]), min(y + bh + pad, gray.shape[0])
    roi = gray[y0:y1, x0:x1]
    m = np.zeros(roi.shape, np.uint8)
    cv2.drawContours(m, [contour - [x0, y0]], -1, 255, -1)
    k = np.ones((3, 3), np.uint8)
    near = cv2.dilate(m, k, iterations=8) & ~cv2.dilate(m, k, iterations=2)   # кольцо вокруг фигуры
    if not near.any() or not m.any():
        return False
    bg, fg = np.median(roi[near > 0]), np.mean(roi[m > 0])
    # по реальным снимкам: стрелка маркером — фон 114…160, линия 16…28; складка ткани — фон тёмный
    return bg >= 90 and bg - fg >= 60


def _deep_defects(contour, area):
    """Точки глубоких «выемок» фигуры. У стрелки их ровно 2 — плечи наконечника."""
    import cv2
    import numpy as np
    c = cv2.approxPolyDP(contour, 0.01 * cv2.arcLength(contour, True), True)
    if len(c) < 5:
        return []
    hull = cv2.convexHull(c, returnPoints=False)
    if hull is None or len(hull) < 3:
        return []
    try:
        d = cv2.convexityDefects(c, np.sort(hull, axis=0))
    except cv2.error:
        return []
    if d is None:
        return []
    d = np.asarray(d).reshape(-1, 4)                 # (N,1,4) или (N,4) — зависит от версии OpenCV
    min_depth = 0.12 * (area ** 0.5)
    pts = c.reshape(-1, 2)
    return [pts[f].astype(float) for _, _, f, depth in d if depth / 256.0 > min_depth]


def _arrow_direction(contour, shape, shoulders=None, line=False):
    import cv2
    import numpy as np
    h, w = shape
    m = np.zeros((h, w), np.uint8)
    cv2.drawContours(m, [contour], -1, 255, -1)
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return None
    pts = np.stack([xs, ys], 1).astype(np.float64)
    center = pts.mean(0)
    evals, evecs = np.linalg.eigh(np.cov((pts - center).T))
    u = evecs[:, 1]                                   # главная ось
    if evals[1] < 1.5 * evals[0]:
        return None
    v = np.array([-u[1], u[0]])
    t, s = (pts - center) @ u, (pts - center) @ v
    lo, hi = t.min(), t.max()
    bins = np.linspace(lo, hi, 21)
    widths = np.array([(s[sel].max() - s[sel].min()) if (sel := (t >= a) & (t < b)).any() else 0
                       for a, b in zip(bins[:-1], bins[1:])])
    head_pos, head_neg = widths[-7:].max(), widths[:7].max()
    if max(head_pos, head_neg) < 1.25 * min(head_pos, head_neg):
        return None
    head_sign = 1 if head_pos > head_neg else -1
    direction = u * head_sign
    # общие признаки стрелки: острие на оси и наконечник по обе стороны оси
    length = hi - lo
    tt = (t - lo) / length if head_sign > 0 else (hi - t) / length    # 0 — хвост, 1 — острие
    tipm, headm = tt > 0.95, tt > 0.7
    if not (tipm.any() and headm.any()):
        return None
    tipoff = abs(s[tipm].mean()) / length
    hmax, hmin = s[headm].max(), -s[headm].min()
    sym = min(hmax, hmin) / max(hmax, hmin, 1e-6)
    if not line and (tipoff > 0.06 or sym < 0.6):
        return None
    if not line:
        # закрашенная стрелка: древко прямое и одинаковой ширины (пятна/складки ткани — нет)
        sw = widths[2:8] if head_sign > 0 else widths[-8:-2]
        # прямота — по средней линии древка (разброс всех точек = просто его толщина)
        edges = bins[2:9] if head_sign > 0 else bins[-9:-2]
        centers = [(s[sel].max() + s[sel].min()) / 2 for a, b in zip(edges[:-1], edges[1:])
                   if (sel := (t >= a) & (t < b)).any()]
        if len(centers) < 3 or np.std(centers) / length > 0.03:
            return None
        if sw.mean() <= 0 or sw.std() / sw.mean() > 0.3:
            return None
        if max(head_pos, head_neg) < 1.6 * max(sw.mean(), 1):
            return None
    if line:
        # Стрелка-линия «↑»: прямое древко + симметричная «галочка», острие на оси.
        # Пороги подобраны по реальным снимкам камеры (стрелка маркером на банке/листе).
        shaft = (tt > 0.1) & (tt < 0.55)
        if not shaft.any():
            return None
        straight = s[shaft].std() / length                           # кривизна древка
        headshaft = max(head_pos, head_neg) / max(np.median(widths[7:14]), 1)
        if (np.sqrt(evals[1] / max(evals[0], 1e-6)) < 3.5 or straight > 0.035 or sym < 0.7
                or tipoff > 0.03 or headshaft < 2.5):
            return None
    if shoulders is not None:
        (ta, sa), (tb, sb) = [((p - center) @ u, (p - center) @ v) for p in shoulders]
        if sa * sb >= 0 or abs(ta - tb) > 0.2 * length:
            return None
        if max(abs(sa), abs(sb)) > 2.5 * max(1e-6, min(abs(sa), abs(sb))):
            return None
        if head_sign * (ta + tb) / 2 < -0.1 * length:
            return None
    angle = (np.degrees(np.arctan2(direction[0], -direction[1])) + 360) % 360
    score = max(head_pos, head_neg) / max(1e-6, min(head_pos, head_neg))
    return {"angle": float(angle), "up": bool(angle <= 45 or angle >= 315), "score": float(score),
            "center": center, "vector": direction}
