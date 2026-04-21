# ХроноМед

Приложение для ведения дневника здоровья: регистрация, профиль пациента, дневниковые записи, аналитика и отчет для врача.

## Что работает

- регистрация и вход по email/паролю;
- персональный профиль здоровья;
- список текущих лекарств;
- дневник самочувствия;
- сохранение данных в SQLite;
- сводка за 14 дней;
- сигналы по боли, настроению и регулярности приема лекарств;
- отчет для врача.

## Скриншоты

### Регистрация

![Экран регистрации](docs/screenshots/registration.png)

### Сводка пациента

![Сводка пациента](docs/screenshots/dashboard.png)

### Отчет для врача

![Отчет для врача](docs/screenshots/report.png)

## Локальный запуск

```powershell
python backend\server.py
```

Открыть на этом компьютере:

```text
http://127.0.0.1:8000
```

## Загрузка на GitHub для проверки

Вариант с автоматическим скриптом:

```powershell
.\publish_to_github.bat
```

Скрипт попросит войти в GitHub, создаст публичный репозиторий `chronomed` и загрузит код.

Вариант вручную:

```powershell
gh auth login
gh repo create chronomed --public --source . --remote origin --push
```

После загрузки отправьте преподавателю ссылку на репозиторий. Для проверки запуска достаточно:

```powershell
git clone REPO_URL
cd chronomed
python backend\server.py
```

## Открыть в любой сети

Чтобы приложение открывалось на любом компьютере из любой сети, его нужно разместить на публичном сервере. В проект добавлены `Dockerfile` и `render.yaml`, поэтому приложение можно деплоить на Docker-хостинг.

После деплоя у приложения будет публичная ссылка вида:

```text
https://chronomed.onrender.com
```

Эта ссылка будет открываться с любого компьютера, телефона или планшета.

## Деплой через Render

1. Загрузите проект в GitHub.
2. Откройте Render и создайте `Blueprint` из репозитория.
3. Render прочитает `render.yaml`, соберет Docker-образ и запустит web-сервис.
4. Для хранения базы используется диск `/data`, переменная `CHRONOMED_DB=/data/chronomed.db` уже указана.
5. После запуска откройте публичный URL сервиса.

## Деплой на любом Docker-сервере

Собрать образ:

```powershell
docker build -t chronomed .
```

Запустить:

```powershell
docker run -d --name chronomed -p 8000:8000 -v chronomed-data:/data chronomed
```

Открыть:

```text
http://SERVER_IP:8000
```

Для домена и HTTPS поставьте перед контейнером reverse proxy, например Caddy, Nginx или Traefik.

## Временный публичный доступ без деплоя

Для демонстрации можно использовать туннель, например Cloudflare Tunnel или ngrok. Сначала запустите приложение:

```powershell
python backend\server.py
```

Потом пробросьте порт `8000` через туннель. Полученная HTTPS-ссылка будет открываться из любой сети, пока работает ваш компьютер и туннель.

## Настройка адреса и порта

```powershell
python backend\server.py --host 0.0.0.0 --port 8000
```

Также поддерживаются переменные окружения:

```powershell
$env:HOST="0.0.0.0"
$env:PORT="8000"
$env:CHRONOMED_DB="C:\chronomed\data\chronomed.db"
python backend\server.py
```

## API

```text
POST /api/auth/register
POST /api/auth/login
POST /api/auth/logout
GET  /api/auth/me
GET  /api/profile
PUT  /api/profile
GET  /api/diary/entries
POST /api/diary/entries
GET  /api/analytics/summary
GET  /api/reports/doctor
POST /api/account/clear-diary
```
