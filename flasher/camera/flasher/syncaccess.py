"""Обмен обучением по HTTPS с сайтом УТИ, по индивидуальному ключу станции."""

import base64
import os
import random
import time
from pathlib import Path
from uuid import uuid4

from requests.exceptions import ConnectTimeout, ReadTimeout

from .site import Site, SiteError
from .settings import Settings


class TrainingStore:
    def __init__(self, s: Settings):
        if not s.site_enabled or not s.site_key.strip():
            raise ValueError("Для обучения включите сайт УТИ и задайте индивидуальный ключ станции")
        if not s.site_url.strip().lower().startswith("https://"):
            raise ValueError("Для обмена снимками необходим HTTPS")
        self.api = Site(s, timeout=(8, 30))
        try:
            try:
                from utilic.core import machine_code
                from utilic.online import saved_token
            except ImportError:
                machine = ""
            else:
                machine = machine_code()
            local_trainer = machine == "EXAMPLE-NOT-CONFIGURED"
            if local_trainer:
                self.api.http.headers.update({"X-Machine-Code": machine, "X-License-Token": saved_token()})
            status = self._request("status")
            self.prefix = f"{int(status['station'])}-"
            self.trainer = status["trainer"] is True
            self.trainer_name = status.get("trainer_name") or ""
            if local_trainer and status.get("license_trainer") and not self.trainer:
                raise ValueError("Сайт не подтвердил лицензию ПК-тренера. Проверьте активацию флешера")
        except Exception:
            self.close()
            raise

    def _request(self, action: str, **fields: str) -> dict:
        stage = {"status": "проверка станции", "list": "список файлов", "read": "загрузка",
                 "write": "отправка", "ack": "подтверждение приёма"}[action]
        if fields.get("path"):
            group = fields["path"].split("/", 1)[0]
            stage += {"samples": " примеров", "checks": " проверок", "model": " модели"}.get(group, "")
        for attempt in range(1, 4):
            try:
                return self.api._req("POST", "camera-training", {"action": action, **fields})
            except SiteError as exc:
                # После отправки POST результат может быть неизвестен. Повторяем только установку связи.
                if isinstance(exc.__cause__, ConnectTimeout):
                    if attempt < 3:
                        time.sleep(2 ** (attempt - 1) + random.random())
                        continue
                    reason = "соединение не установлено за 3 попытки (ConnectTimeout). Проверьте сеть и VPN"
                elif isinstance(exc.__cause__, ReadTimeout):
                    reason = "сайт не ответил за 30 с (ReadTimeout)"
                elif exc.status == 404 and action == "status":
                    raise ValueError("Проверка станции: сайт не нашёл API обучения (HTTP 404)") from exc
                else:
                    reason = str(exc)
                raise SiteError(f"{stage}: {reason}", offline=exc.offline, status=exc.status) from exc

    def listdir(self, path: str) -> list[str]:
        return self._request("list", path=path)["items"]

    def read(self, path: str) -> bytes | None:
        value = self._request("read", path=path)["data"]
        return base64.b64decode(value, validate=True) if value is not None else None

    def write(self, path: str, data: bytes) -> None:
        self._request("write", path=path, data=base64.b64encode(data).decode("ascii"))

    def put(self, local: str, path: str) -> None:
        self.write(path, Path(local).read_bytes())

    def get(self, path: str, local: str) -> bool:
        data = self.read(path)
        if not data:
            return False
        tmp = Path(f"{local}.{uuid4().hex}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, local)
        finally:
            tmp.unlink(missing_ok=True)
        return True

    def remove(self, path: str) -> None:
        self._request("ack", path=path)

    def rmdir(self, path: str) -> None:
        # Очистка каталогов — на стороне сайта.
        pass

    def close(self) -> None:
        self.api.http.close()
