# Деплой на antonesa · Ubuntu 24.04

Эти команды подготовлены для будущего деплоя. В рамках работы SSH на сервер не выполнялся. Сначала завершите локальные pytest и E2E из README. Не переносите тестовый volume и `.local-test-credentials` на рабочий сервер.

## 1. Docker и папки

Подключение, когда сервер станет доступен:

```sh
ssh antonesa
docker --version
docker compose version
```

Если Docker отсутствует, установите из официального репозитория Docker для Ubuntu:

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
printf '%s\n' "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

Перезайдите в SSH после добавления в группу. Группа docker даёт административные права на хост.

```sh
sudo mkdir -p /data/math-site
sudo chown "$USER:$(id -gn)" /data/math-site
mkdir -p /data/math-site/site /data/math-site/content/_src/december
```

С Макбука, из `site/`, перенесите исходники и материалы, не копируя секреты и локальные данные:

```sh
rsync -av --exclude=.env --exclude=.local-test-credentials --exclude=.venv --exclude=.data --exclude=.git --exclude=node_modules --exclude=qa/previews ./ antonesa:/data/math-site/site/
rsync -av ../2026-12_Декабрь/ antonesa:/data/math-site/content/2026-12_Декабрь/
rsync -av --exclude=__pycache__ --exclude=qa --exclude=artifacts ../_src/december/ antonesa:/data/math-site/content/_src/december/
```

В контейнер материалы монтируются только для чтения. На сервере:

```sh
cd /data/math-site/site
cp .env.example .env
chmod 600 .env
```

Укажите в `.env`:

```dotenv
APP_PORT=8410
CONTENT_MOUNT=../content
DATA_VOLUME=math_site_production
COOKIE_SECURE=true
OPENAI_API_KEY=
OPENAI_MODEL=gpt-6.1-terra
AI_DAILY_LIMIT=40
```

Реальный ключ добавляется через редактор на сервере, без истории shell и коммитов. До настройки HTTPS для проверки HTTP можно временно поставить `COOKIE_SECURE=false`; перед внешним входом вернуть true.

## 2. Проверка и запуск

```sh
docker compose build
docker compose run --rm app python -m pytest -q
docker compose up -d
docker compose ps
curl --fail http://127.0.0.1:8410/health
docker compose exec app python -m app.cli check-content
docker compose exec app python -m app.cli create-tutor
```

Ученика создайте через кабинет. Для доступа до настройки домена можно сделать SSH-перенаправление с Макбука:

```sh
ssh -L 8410:127.0.0.1:8410 antonesa
```

Открыть `http://localhost:8410`; для такого HTTP нужен `COOKIE_SECURE=false`. Основной процесс живёт в одном контейнере, `restart: unless-stopped`, healthcheck каждые 30 секунд. Порт привязан к `127.0.0.1` хоста.

## 3. Cloudflare Tunnel

Потребуются домен в Cloudflare и токен туннеля. В панели Cloudflare Zero Trust создайте туннель `<TUNNEL_NAME>` и public hostname `<math.example.com>` с service URL `http://localhost:8410`. TLS заканчивается в Cloudflare; браузер получает HTTPS.

Установите `cloudflared` для архитектуры сервера из официального репозитория/релиза Cloudflare. Например, для amd64:

```sh
curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o /tmp/cloudflared.deb
sudo dpkg -i /tmp/cloudflared.deb
```

Для arm64 используйте `cloudflared-linux-arm64.deb`. Скопируйте команду установки службы из панели Cloudflare; форма команды:

```text
sudo cloudflared service install <CLOUDFLARE_TUNNEL_TOKEN>
sudo systemctl enable --now cloudflared
sudo systemctl status cloudflared
```

Подставляйте токен только локально на сервере; не сохраняйте его в репозиторий. Альтернатива — настройка службы с защищённым файлом environment/конфигурации согласно инструкции Cloudflare, чтобы токен не остался в истории команд. Приложению токен туннеля не нужен. Порт 8410 в роутере/фаерволе открывать не нужно.

Верните `COOKIE_SECURE=true`, затем:

```sh
docker compose up -d --force-recreate
```

Проверьте вход и выход через `https://<math.example.com>`. Приложение не доверяет произвольным внешним X-Forwarded-For; URL редиректов относительные. Если туннель запускается отдельным контейнером, `localhost` означает сам контейнер: используйте осознанную сетевую конфигурацию, а не публикуйте приложение на `0.0.0.0` хоста.

## 4. Альтернатива: Tailscale

Установите Tailscale по официальной инструкции для Ubuntu, подключите сервер и устройства репетитора/ученика к своей tailnet. Публичного домена не требуется. Для HTTPS внутри tailnet:

```sh
sudo tailscale up
sudo tailscale serve --bg http://127.0.0.1:8410
tailscale serve status
```

Используйте выданный Tailscale HTTPS-адрес и `COOKIE_SECURE=true`. Не включайте Funnel, если публичный доступ не нужен. Внешние аккаунты в ходе этой работы не создавались.

## 5. Обновление

1. На Макбуке обновите снимок движка при необходимости, добейтесь зелёного pytest/E2E.
2. На сервере сделайте резервную копию:

```sh
cd /data/math-site/site
docker compose exec -T app python -m app.cli backup
```

3. Перенесите исходники тем же `rsync`, сохраняя серверный `.env`. Добавьте новые материалы в `../content/20YY-MM_Название/`.
4. Соберите и проверьте новый образ без остановки старого:

```sh
docker compose build
docker compose run --rm app python -m pytest -q
docker compose up -d
curl --fail http://127.0.0.1:8410/health
docker compose logs --tail 100 app
```

Изменение схемы БД потребует подготовленной миграции. Не применяйте несовместимое обновление через `create_all`. При изменении только Markdown/PDF достаточно `docker compose restart app`; не меняйте seed и номера пунктов уже решённой редакции.

## 6. Бэкапы и восстановление

Приложение при запуске и затем раз в московские сутки делает согласованный SQLite backup в `/data/backups/math-YYYY-MM-DD.sqlite3`, оставляя 30 дат. Если приложение выключено, бэкап не выполняется. После запуска создаётся актуальный. Ручной:

```sh
docker compose exec -T app python -m app.cli backup
docker compose cp app:/data/backups ./backups-export
```

Ежедневные файлы содержат БД, а фото и секрет сессий лежат отдельно. Периодически копируйте **весь `/data`** на другой диск. Для полной копии с остановленным приложением:

```sh
docker compose stop app
docker compose run --rm --no-deps --user root -v "$PWD:/export" app sh -c 'tar -czf /export/math-data-backup.tgz -C /data .'
docker compose up -d app
```

Полученный архив содержит персональные данные: храните его в закрытом каталоге, затем перенесите вне сервера. Не коммитьте архив.

Восстановление БД из ежедневного файла (приложение останавливается; перед заменой создаётся копия текущей БД):

```sh
./scripts/restore.sh /data/backups/math-2026-12-10.sqlite3
```

Полное восстановление архива в уже созданный volume:

```sh
docker compose stop app
docker compose run --rm --no-deps --user root -v "$PWD:/import:ro" app sh -c 'tar -xzf /import/math-data-backup.tgz -C /data && chown -R 10001:10001 /data'
docker compose up -d app
```

Восстанавливайте поверх чистого/отдельного volume, чтобы не оставить файлы от другой БД. `.env` и Cloudflare/Tailscale хранятся отдельно от volume. Логи: `docker compose logs --tail 100 -f app`. Остановка: `docker compose stop`; `down -v` удалит данные и для обычной остановки не используется.

Официальные инструкции: [Docker Engine для Ubuntu](https://docs.docker.com/engine/install/ubuntu/), [Cloudflare Tunnel как служба](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/local-management/as-a-service/linux/), [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve).
