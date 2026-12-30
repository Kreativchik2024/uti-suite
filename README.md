# УТИ · Учёт и Флешер

В репозитории два проекта: веб-приложение для учёта операций и программа для настройки и проверки оборудования на Windows. Это публичный снимок исходников. История разработки, рабочие данные и готовые сборки в него не входят.

| Каталог | Назначение | Стек |
| --- | --- | --- |
| [site](site) | Учёт сборки, проверок и ремонтов, справочники, поиск, отчёты и статистика | Laravel 13, PHP 8.4, Vite |
| [flasher](flasher) | УТИ Флешер 2.0.5: оболочка, камера, модуль связи, мини-ПК, роутер и MassPing | Python 3.13, PySide6, PyInstaller |

## Сайт

В каталоге `site` находятся [маршруты](site/routes), [конфигурация](site/config), [сервисы](site/app/Services) и [миграции](site/database/migrations). Для локальной проверки используйте отдельное окружение с PHP 8.4.1 или новее, Composer, SQLite и Node.js.

```powershell
cd site
composer install
Copy-Item .env.example .env
php artisan key:generate
New-Item -ItemType File database/database.sqlite
php artisan migrate
npm install --ignore-scripts
npm run build
php artisan serve
```

Для графиков статистики подключите собственную копию Chart.js 4 как `site/public/vendor/chart.umd.min.js`. Внешние службы и почта требуют отдельной настройки. В [примере окружения](site/.env.example) ключи пустые. Используйте новые значения для собственной установки.

## Флешер

Точка входа — [main.py](flasher/uti_flasher/main.py). Зависимости перечислены в [requirements.txt](flasher/uti_flasher/requirements.txt), состав приложения — в [UTIFlasher.spec](flasher/uti_flasher/UTIFlasher.spec).

В копии для ознакомления адреса заменены примерами из документационных диапазонов, автоматическое удаление других установок отключено. Проверочные ключи задаются через `UTI_LICENSE_PUBLIC_KEY`, `UTI_TOKEN_PUBLIC_KEY` и `UTI_RELEASE_PUBLIC_KEY`. Приватные ключи в приложение не входят.

Для сборки и полной самопроверки нужны собственные ресурсы стенда:

- сертификат доверенного центра в `flasher/camera/assets/certs/uti_root_ca.pem` и `flasher/MANET/assets/certs/uti_root_ca.pem`;
- модель `flasher/camera/assets/models/mobilenetv2-12.onnx`;
- эталон `flasher/minipc/minipc/golden.json.gz` и контрольные суммы соответствующих образов и инструментов мини-ПК.

Без этих ресурсов проверка комплектации не пройдёт. До подключения оборудования настройте свои профили и адреса. Реальные конфигурации, снимки, журналы, базы данных, инструменты выпуска ключей и пакеты обновлений исключены.

## Права

© 2026 Смирнов Александр Вадимович. Все права защищены. Публикация исходного кода для ознакомления не предоставляет свободную лицензию. [Условия правообладателя](site/LICENSE). Сторонние компоненты и шрифты распространяются на условиях их авторов.
