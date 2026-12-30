"""Диалог обучения нейросетевой проверки."""

import html
import os
import threading
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from .. import __version__
from .. import camera_api as ca
from .. import learn
from ..neural import KINDS as NET_KINDS
from ..pipeline import Reporter
from ..settings import Settings
from .common import C, FitDialog, caption, dark_titlebar, scrollable
from .review import ReviewDialog
from .workers import SyncThread


class TrainingDialog(FitDialog):
    """Обучение: сколько примеров, точность, режим; разметка старых снимков; снимок с камеры."""

    MODES = [("auto", "Модель решает сама, когда уверена (иначе спрашивает оператора)"),
             ("ask", "Всегда спрашивать оператора (модель только подсказывает)"),
             ("off", "Не проверять снимки (только автоматика, как раньше)")]

    def __init__(self, s: Settings, parent=None, busy=False):
        super().__init__(parent)
        self.s = s
        self.setWindowTitle("Обучение проверки снимков")
        self.setMinimumWidth(620)
        self.lr = learn.get(s.dataset_dir())
        lay = QVBoxLayout(scrollable(self))
        lay.setSpacing(10)
        lay.addWidget(caption("Режим проверки снимков"))
        self.mode = QComboBox()
        for key, text in self.MODES:
            self.mode.addItem(text, key)
        self.mode.setCurrentIndex(max(0, self.mode.findData(s.review_mode)))
        self.mode.currentIndexChanged.connect(self._mode)
        lay.addWidget(self.mode)
        from .. import neural as _neural
        self.net_on = QCheckBox("Вторая модель — нейросеть (тепловизор и дневная камера)")
        self.net_on.setChecked(bool(getattr(s, "net_enabled", True)))
        self.net_on.setToolTip("Сама решает, только если согласны обе модели.\n"
                               "Нейросеть смотрит на всю картинку и страхует от брака нового вида, который\n"
                               "основная модель (зерно, полосы, резкость, фокус) не видит. Учится на тех же оценках.\n"
                               "Дневная камера — по трём снимкам зума (до / приближение / после).\n"
                               "Модели не согласны — снимок покажут оператору.")
        if not os.path.isfile(_neural.model_path()):
            self.net_on.setEnabled(False)
            self.net_on.setToolTip("Нейросеть недоступна: нет файла модели.")
        self.net_on.toggled.connect(self._net_toggle)
        lay.addWidget(self.net_on)
        lay.addWidget(caption("Чему научилась модель"))
        self.stats = QLabel()
        self.stats.setTextFormat(Qt.RichText)
        self.stats.setWordWrap(True)
        lay.addWidget(self.stats)
        note = QLabel(f"Модель начинает решать сама, когда есть хотя бы {learn.MIN_GOOD} хороших и "
                      f"{learn.MIN_BAD} бракованных примеров, и только когда уверена на "
                      f"{learn.AUTO_HI * 100:.0f}%. Сомнительные снимки она всё равно покажет оператору, "
                      f"а также любые снимки, не похожие ни на один хороший (например, с лёгкой рябью). "
                      f"У тепловизора в окне оценки — ещё и центр кадра ×2 с усиленным контрастом: там рябь видна.")
        note.setWordWrap(True)
        note.setObjectName("subtitle")
        lay.addWidget(note)
        self.b_scan_zoom = QPushButton("Разметить из журналов: зум")
        self.b_scan = QPushButton("Разметить из журналов: тепловизор")
        self.b_cam = QPushButton("Тепловизор: снимок с подключённой камеры")
        self.b_zoom = QPushButton("Зум: прогон на подключённой камере (до / приближение / после)")
        self.b_syn = QPushButton("Добавить искусственные примеры брака")
        self.b_syn.setToolTip("Из хороших примеров делаются заведомо плохие: тепловизор — с лёгкой рябью\n"
                              "(рябь настоящей бракованной камеры, ослабленная до 10…30%), зум — размытый\n"
                              "«после», зум не сработал, не вернулся. Так модель учится видеть то,\n"
                              "чего в настоящих браках ещё не было. Настоящие примеры важнее — у искусственных вес 0,5.")
        self.b_unsyn = QPushButton("Убрать искусственные примеры")
        self.b_dir = QPushButton("Папка с примерами")
        self.b_export = QPushButton("Экспорт обучения в файл")
        self.b_import = QPushButton("Импорт обучения с других копий")
        self.b_export.setToolTip("Все примеры со снимками — в один .zip. Перенесите его на другую копию\n"
                                 "программы и нажмите там «Импорт»: модели станут одинаковыми.")
        self.b_import.setToolTip("Добавить примеры из .zip других копий (можно выбрать несколько файлов).\n"
                                 "Повторы пропускаются, переоценённые снимки берутся по свежей оценке.\n"
                                 "Схема: все копии делают экспорт → одна собирает импортом всё →\n"
                                 "делает экспорт → остальные импортируют его. Тогда все решают одинаково.")
        self.b_scan.clicked.connect(lambda: self.label_logs("thermal"))
        self.b_scan_zoom.clicked.connect(lambda: self.label_logs("zoom"))
        self.b_cam.clicked.connect(self.label_camera)
        self.b_zoom.clicked.connect(self.label_zoom)
        self.b_syn.clicked.connect(self.add_synthetic)
        self.b_unsyn.clicked.connect(self.remove_synthetic)
        self.b_dir.clicked.connect(self.open_dir)
        self.b_export.clicked.connect(self.export_training)
        self.b_import.clicked.connect(self.import_training)
        for b in (self.b_cam, self.b_zoom):
            b.setEnabled(not busy)
            if busy:
                b.setToolTip("Недоступно, пока идёт прошивка")
        for b in (self.b_scan_zoom, self.b_scan, self.b_cam, self.b_zoom, self.b_syn):
            lay.addWidget(b)
        row = QHBoxLayout()
        row.addWidget(self.b_unsyn)
        row.addWidget(self.b_dir)
        lay.addLayout(row)
        lay.addWidget(caption("Обмен обучением между копиями программы"))
        row2 = QHBoxLayout()
        row2.addWidget(self.b_export)
        row2.addWidget(self.b_import)
        lay.addLayout(row2)
        # ---- общее обучение через сервер ----
        from .. import sync as _sync
        self._sync = _sync
        lay.addWidget(caption("Общее обучение через сервер"))
        self.sync_on = QCheckBox("Обмениваться с сервером обучения")
        self.sync_on.setToolTip("Примеры — на сервер, общая модель — с сервера")
        self.sync_on.setChecked(bool(s.sync_enabled))
        self.via_site = QCheckBox("Через сайт УТИ по ключу станции (без пароля SSH)")
        self.via_site.setChecked(s.sync_via_site)
        self.via_site.setToolTip("Тренера назначает администратор сайта в разделе «Станции»")
        self.sync_trainer = QCheckBox(f"Этот компьютер ({_sync.this_pc()}) — тренер")
        self.sync_trainer.setToolTip("Тренер собирает примеры всех копий, обучает и выкладывает общую модель")
        self.sync_trainer.setChecked(_sync.is_trainer(s))
        form = QFormLayout()
        self.sync_host = QLineEdit(s.sync_host)
        self.sync_host.setPlaceholderText("Укажите адрес SSH или общую папку")
        self.sync_host.setToolTip("Можно указать несколько адресов через запятую.")
        self.sync_user = QLineEdit(s.sync_user)
        self.sync_pass = QLineEdit(s.sync_password)
        self.sync_pass.setEchoMode(QLineEdit.Password)
        self.sync_pass.setPlaceholderText("Введите пароль для этого сервера")
        self.sync_host.textEdited.connect(lambda _: self.sync_pass.clear())
        self.sync_user.textEdited.connect(lambda _: self.sync_pass.clear())
        self.sync_dir = QLineEdit(s.sync_dir)
        form.addRow("Сервер (SSH)", self.sync_host)
        form.addRow("Пользователь", self.sync_user)
        form.addRow("Пароль", self.sync_pass)
        form.addRow("Папка на сервере", self.sync_dir)
        self._sync_fields = (self.sync_host, self.sync_user, self.sync_pass, self.sync_dir)
        self.sync_state = QLabel()
        self.sync_state.setWordWrap(True)
        self.sync_state.setObjectName("subtitle")
        self.b_sync = QPushButton("Синхронизировать сейчас")
        self.b_sync.clicked.connect(self.sync_now)
        lay.addWidget(self.sync_on)
        lay.addWidget(self.via_site)
        lay.addWidget(self.sync_trainer)
        self.server_form = form
        lay.addLayout(form)
        self.via_site.toggled.connect(self._change_transport)
        self._show_transport()
        lay.addWidget(self.sync_state)
        lay.addWidget(self.b_sync)
        for w in (self.sync_on, self.sync_trainer):
            w.toggled.connect(self._save_sync)
        for w in self._sync_fields:
            w.editingFinished.connect(self._save_sync)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.refresh()

    def _show_transport(self):
        visible = not self.via_site.isChecked()
        self.sync_trainer.setVisible(visible)
        for field in self._sync_fields:
            self.server_form.setRowVisible(field, visible)

    def _change_transport(self):
        self.s.sync_via_site = self.via_site.isChecked()
        self._show_transport()
        self._save_sync()

    def _mode(self):
        self.s.review_mode = self.mode.currentData()
        try:
            self.s.save()
        except OSError as e:                          # в т.ч. сбой шифрования пароля — показать
            QMessageBox.warning(self, "Настройки", f"Настройки не сохранены: {e}")

    def _net_toggle(self, on):
        self.s.net_enabled = bool(on)
        try:
            self.s.save()
        except OSError as e:                          # в т.ч. сбой шифрования пароля — показать
            QMessageBox.warning(self, "Настройки", f"Настройки не сохранены: {e}")
        self.refresh()

    def refresh(self):
        try:
            found = self.lr.scan_logs(self.s.logs_dir())
        except OSError:
            found = []
        for b, k, text in ((self.b_scan_zoom, "zoom", "зум"), (self.b_scan, "thermal", "тепловизор")):
            n = sum(1 for x in found if x[0] == k)
            b.setText(f"Разметить из журналов: {text} — неразмечено {n}")
        rows = []
        for kind, title in learn.KINDS.items():
            st = self.lr.stats(kind)
            acc = st.get("accuracy")
            state = (f'<span style="color:{C["green"]}">решает сама</span>' if st.get("ready")
                     else f'<span style="color:{C["amber"]}">учится</span>')
            syn = st.get("n_syn") or 0
            rows.append(f"<b>{title}</b>: хороших {st.get('n_good') or 0}, брака {st.get('n_bad') or 0}"
                        + (f" (+{syn} искусственных)" if syn else "") + f" — {state}"
                        + (f", точность {acc * 100:.0f}%" if acc is not None else "")
                        + ((" · нейросеть обучена" if st.get("net") else " · нейросеть обучится при запуске")
                           if kind in NET_KINDS and getattr(self.s, "net_enabled", True) else ""))
        sh = self.lr.shared()
        if sh:
            rows.append(f'<span style="color:{C["cyan"]}">Решает общая модель с сервера</span> — обучена на '
                        f'{html.escape(sh.get("computer") or "тренере")} {(sh.get("time") or "")[:16].replace("T", " ")}'
                        " (числа выше — по всем копиям)")
        self.stats.setText("<br>".join(rows))
        if hasattr(self, "sync_state"):
            if not self.s.sync_via_site and self.sync_trainer.isChecked() != self._sync.is_trainer(self.s):
                self.sync_trainer.blockSignals(True)
                self.sync_trainer.setChecked(self._sync.is_trainer(self.s))
                self.sync_trainer.blockSignals(False)
            last = SyncThread.last
            role = ("тренер — собирает примеры и выкладывает модель" if self._sync.is_trainer(self.s)
                    else f"получает модель от тренера ({self.s.sync_trainer_pc or 'не назначен'})")
            if self.s.sync_via_site and not self._sync.is_trainer(self.s):
                trainer = getattr(self.s, "_site_trainer_name", None)
                role = ("УТИ: ожидается первый обмен" if trainer is None else
                        f"получает модель от станции «{trainer}»" if trainer else "на сайте не назначен тренер")
            res = ("—" if last["ok"] is None else
                   f'{last["time"]}: ' + ("[OK] " if last["ok"] else "[ошибка] ") + last["text"])
            self.sync_state.setText(f"Номер этой копии: {self.lr.copy_id()} · роль: {role}\n"
                                    f"Последний обмен: {res}")

    def _save_sync(self):
        s = self.s
        s.sync_enabled = self.sync_on.isChecked()
        s.sync_host = self.sync_host.text().strip()
        s.sync_user = self.sync_user.text().strip()
        s.sync_password = self.sync_pass.text()
        s.sync_dir = self.sync_dir.text().strip() or "camera_flasher_training"
        me = self._sync.this_pc()
        if not s.sync_via_site and self.sync_trainer.isChecked():
            s.sync_trainer_pc = me
        elif not s.sync_via_site and self._sync.is_trainer(s):
            s.sync_trainer_pc = ""
        try:
            s.save()
        except OSError as e:                          # в т.ч. сбой шифрования пароля — показать
            QMessageBox.warning(self, "Настройки", f"Настройки не сохранены: {e}")
        self.refresh()

    def sync_now(self):
        self._save_sync()
        if not self.s.sync_via_site and self._sync.is_trainer(self.s):
            self.lr.set_shared(None)

        def work(stop):
            return self._sync.sync(self.s, self.lr, __version__)
        res, err, _ = self._in_background("Обмен с сервером обучения…", work)
        ok = err is None
        text = self._sync.describe(res) if ok else f"{type(err).__name__}: {err}"
        SyncThread.last = {"ok": ok, "text": text, "time": datetime.now().strftime("%d.%m %H:%M:%S")}
        self.refresh()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "Сервер обучения", text)

    def _ask(self, kind, images, captions, extra, where, progress=""):
        try:
            feats = learn.features(kind, images, extra)
        except Exception as e:
            QMessageBox.warning(self, "Снимок", f"Снимок не прочитан: {e}")
            return "skip", None
        hint = [learn.describe(kind, feats)]
        odd = list(dict.fromkeys(self.lr.unfamiliar(kind, feats)))
        if odd:
            hint.append("Необычно: " + "; ".join(odd))
        if extra.get("problems_text"):
            hint.append("Автоматика: " + extra["problems_text"])
        shown, caps = learn.display(kind, images)
        if kind != "thermal":
            caps = captions
        req = {"kind": kind, "title": learn.KINDS[kind], "images": shown, "captions": caps,
               "hint": "\n".join(hint), "prob": self.lr.predict(kind, feats), "where": where}
        d = ReviewDialog(req, self, labeling=True, progress=progress)
        dark_titlebar(d)
        d.exec()
        return d.answer, feats

    def label_logs(self, kind=None):
        items = [x for x in self.lr.scan_logs(self.s.logs_dir()) if kind is None or x[0] == kind]
        if not items:
            what = f" ({learn.KINDS[kind].lower()})" if kind else ""
            QMessageBox.information(self, "Разметка", f"Новых снимков в журналах{what} нет — всё уже размечено.")
            return
        items.sort(key=lambda x: x[4], reverse=True)               # сначала свежие
        done = 0
        for i, (kind, key, images, extra, where) in enumerate(items, 1):
            caps = ["Тепловизор"] if kind == "thermal" else ["До", "Приближение", "После"]
            ans, feats = self._ask(kind, images, caps, extra, f"Журнал: {where}", f"{i} из {len(items)}")
            if ans not in ("good", "bad", "skip"):
                break
            if ans != "skip":
                self.lr.add(kind, key, images, feats, ans == "good", {"extra": extra, "by": "operator", "from": "logs"})
                done += 1
                self.refresh()
        if done:
            QMessageBox.information(self, "Разметка", f"Размечено снимков: {done}. Модель переобучена.")

    def label_camera(self):
        s = self.s
        path, err, sn, ip = None, "", "", None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ip = next((i for i in s.ip_order() if ca.is_online(i)), None)
            if not ip:
                err = f"Камера не отвечает ни на {s.new_ip}, ни на {s.old_ip}"
            else:
                cam = None
                for u, p in ((s.root_user, s.root_password), (s.admin_user, s.password)):
                    try:
                        cam = ca.Camera(ip)
                        cam.login(u, p)
                        break
                    except Exception:
                        cam = None
                if not cam:
                    err = "Не удалось войти в камеру"
                else:
                    r = cam.call_ok("magicBox.getSerialNo")[1]
                    sn = r.get("sn", "") if isinstance(r, dict) else ""
                    d = os.path.join(s.logs_dir(), "manual")
                    os.makedirs(d, exist_ok=True)
                    path = os.path.join(d, f"thermal_{sn or 'camera'}_{datetime.now():%Y%m%d_%H%M%S}.jpg")
                    if not cam.snapshot(path, channel=2):
                        err, path = "Тепловизор не дал снимок", None
                    cam.logout()
        except Exception as e:
            err, path = str(e), None
        finally:
            QApplication.restoreOverrideCursor()
        if not path:
            QMessageBox.warning(self, "Снимок", err)
            return
        ans, feats = self._ask("thermal", [path], ["Тепловизор"], {}, f"Камера {sn} ({ip})")
        if ans in ("good", "bad") and feats:
            self.lr.add("thermal", os.path.normpath(path), [path], feats, ans == "good",
                        {"serial": sn, "by": "operator", "from": "camera"})
            self.refresh()

    def _in_background(self, text, func):
        """Долгая работа с камерой — в отдельном потоке, окно не замирает; «Отмена» — остановка."""
        from PySide6.QtWidgets import QProgressDialog
        stop = threading.Event()
        box = {}

        def run():
            try:
                box["result"] = func(stop)
            except Exception as e:                       # noqa: BLE001 — показать оператору
                box["error"] = e
        th = threading.Thread(target=run, daemon=True)
        dlg = QProgressDialog(text, "Отмена", 0, 0, self)
        dlg.setWindowTitle("Камера")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.canceled.connect(stop.set)
        dlg.show()
        th.start()
        while th.is_alive():
            QApplication.processEvents()
            th.join(0.05)
        dlg.close()
        return box.get("result"), box.get("error"), stop.is_set()

    def label_zoom(self):
        """Прогон зума на подключённой камере (как при прошивке) → оценка → пример для обучения.
        Плохие примеры: закрыть объектив, направить на близкий предмет и т. п."""
        from .. import pipeline
        s = self.s

        class _Quiet(Reporter):
            def log(self, msg, kind="info"):
                pass

        def work(stop):
            ip = next((i for i in s.ip_order() if ca.is_online(i)), None)
            if not ip:
                raise RuntimeError(f"Камера не отвечает ни на {s.new_ip}, ни на {s.old_ip}")
            cam = None
            for u, p in ((s.root_user, s.root_password), (s.admin_user, s.password)):
                try:
                    cam = ca.Camera(ip)
                    cam.login(u, p)
                    break
                except Exception:
                    cam = None
            if not cam:
                raise RuntimeError("Не удалось войти в камеру")
            try:
                r = cam.call_ok("magicBox.getSerialNo")[1]
                sn = r.get("sn", "") if isinstance(r, dict) else ""
                d = os.path.join(s.logs_dir(), "manual", f"zoom_{sn or 'camera'}_{datetime.now():%Y%m%d_%H%M%S}")
                os.makedirs(d, exist_ok=True)
                ctx = pipeline.Context(s, _Quiet(), stop, d)
                ctx._ip = ip
                try:
                    ok, problems = pipeline.zoom_cycle(ctx, cam, "1")
                finally:
                    ctx.close()
                return sn, ip, ok, problems, ctx.last_zoom
            finally:
                try:
                    cam.logout()
                except Exception:
                    pass

        res, err, cancelled = self._in_background("Прогон зума: до → приближение → после…\n"
                                                  "Камера фокусируется, это займёт до минуты.", work)
        if cancelled:
            return
        if err or not res:
            QMessageBox.warning(self, "Зум", f"Прогон не выполнен: {err}")
            return
        sn, ip, ok, problems, z = res
        extra = {"z": list(z["z"]), "problems": len(problems), "problems_text": "; ".join(problems)}
        ans, feats = self._ask("zoom", z["images"], ["До", "Приближение", "После"], extra, f"Камера {sn} ({ip})")
        if ans in ("good", "bad") and feats:
            self.lr.add("zoom", os.path.normpath(z["images"][0]), z["images"], feats, ans == "good",
                        {"serial": sn, "by": "operator", "from": "camera",
                         "extra": {"z": extra["z"], "problems": extra["problems"]}})
            self.refresh()

    def add_synthetic(self):
        self.s.synthetic_on = True
        try:
            self.s.save()
        except OSError as e:                          # в т.ч. сбой шифрования пароля — показать
            QMessageBox.warning(self, "Настройки", f"Настройки не сохранены: {e}")
        res, err, _ = self._in_background("Делаю искусственные примеры брака и переобучаю модели…",
                                          lambda stop: {k: self.lr.add_synthetic(k) for k in learn.KINDS})
        self.refresh()
        if err:
            QMessageBox.warning(self, "Обучение", f"Не получилось: {err}")
            return
        text = ", ".join(f"{learn.KINDS[k].lower()} — {n}" for k, n in res.items())
        QMessageBox.information(self, "Обучение", f"Добавлено искусственных примеров брака: {text}.\n"
                                "Нужны настоящие хорошие примеры — из них делаются плохие.")

    def remove_synthetic(self):
        self.s.synthetic_on = False                      # и тренер их больше не добавляет
        try:
            self.s.save()
        except OSError as e:                          # в т.ч. сбой шифрования пароля — показать
            QMessageBox.warning(self, "Настройки", f"Настройки не сохранены: {e}")
        n = sum(self.lr.remove_synthetic(k) for k in learn.KINDS)
        self.refresh()
        QMessageBox.information(self, "Обучение", f"Убрано искусственных примеров: {n}.")

    def export_training(self):
        name = f"обучение_{os.environ.get('COMPUTERNAME', 'копия')}_{datetime.now():%Y%m%d_%H%M}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт обучения", os.path.join(os.path.expanduser("~"), "Desktop", name),
                                              "Обучение (*.zip)")
        if not path:
            return
        res, err, _ = self._in_background("Упаковываю примеры и снимки…",
                                          lambda stop: self.lr.export_zip(path, __version__))
        if err:
            QMessageBox.warning(self, "Экспорт", f"Не получилось: {err}")
            return
        text = ", ".join(f"{learn.KINDS[k].lower()} — {n}" for k, n in res.items())
        QMessageBox.information(self, "Экспорт", f"Сохранено примеров: {text}.\n{path}\n\n"
                                "Перенесите файл на другую копию и нажмите там «Импорт обучения».")

    def import_training(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Импорт обучения", os.path.join(os.path.expanduser("~"), "Desktop"),
                                                "Обучение (*.zip)")
        if not paths:
            return

        def work(stop):
            out = []
            for p in paths:
                if stop.is_set():
                    break
                try:
                    res, man = self.lr.import_zip(p)
                    out.append((p, res, man, None))
                except Exception as e:                   # noqa: BLE001 — показать оператору
                    out.append((p, None, None, e))
            return out
        res, err, _ = self._in_background("Добавляю примеры и переобучаю модели…", work)
        self.refresh()
        if err:
            QMessageBox.warning(self, "Импорт", f"Не получилось: {err}")
            return
        lines = []
        for p, r, man, e in res or []:
            if e:
                lines.append(f"[ошибка] {os.path.basename(p)}: {e}")
                continue
            src = man.get("computer") or man.get("copy_id", "")
            parts = [f"{learn.KINDS[k].lower()}: +{a}" + (f", обновлено {u}" if u else "") for k, (a, u) in r.items()]
            lines.append(f"[OK] {os.path.basename(p)} ({src}, {man.get('time', '')[:16].replace('T', ' ')}): " + "; ".join(parts))
        QMessageBox.information(self, "Импорт", "\n".join(lines) or "Ничего не импортировано.")

    def open_dir(self):
        d = self.s.dataset_dir()
        os.makedirs(d, exist_ok=True)
        os.startfile(d)
