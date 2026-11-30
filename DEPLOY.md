# Развёртывание через dc-bridge

Эти команды выполняет пользователь на указанных машинах. Локальная подготовка
не включает SSH, деплой или push. Все команды Compose — из корня репозитория.

Маршрут: **https://преподавание.я-точно-не-в.рф → dc-bridge
212.109.223.165 (Caddy, HTTPS) → WireGuard → antonesa:8410**.
WireGuard уже настроен: dc-bridge — `10.88.0.1`, интерфейс `wg0`, сеть
`10.88.0.0/24`. Адрес antonesa (`ANTONESA_WG_IP`) сообщает пользователь.
В примерах `10.88.0.X` — плейсхолдер, его нужно заменить реальным IPv4.

## 1. DNS и проверка WireGuard

Создайте DNS **A** для `преподавание.я-точно-не-в.рф` на **212.109.223.165**.
Punycode полного имени: `xn--80aafgeeu3beibk.xn------hddn0cbfb1b6c6e.xn--p1ai`.
Не создавайте AAAA без настроенного IPv6. Проверьте распространение записи:

```sh
dig +short A xn--80aafgeeu3beibk.xn------hddn0cbfb1b6c6e.xn--p1ai
dig @1.1.1.1 +short A xn--80aafgeeu3beibk.xn------hddn0cbfb1b6c6e.xn--p1ai
```

Ожидается `212.109.223.165`. На dc-bridge порты 80/443 должны быть доступны
для HTTPS и автоматических сертификатов Caddy. На antonesa проверьте `ip -4 addr show wg0`;
на dc-bridge — `ip route get 10.88.0.X`: источник к antonesa должен быть `10.88.0.1`.

## 2. antonesa: данные на RAID и .env

Нужны Docker и Compose v2. Разместите репозиторий, например, в `/opt/math-site`.
Проверьте `findmnt /data` и `lsblk`: `/data` должен находиться на RAID1 **md0**.
Если массив не смонтирован, остановитесь. Данные хранятся в `/data/math-site`,
логин Codex — отдельно. Администратор создаёт каталоги для uid/gid контейнеров:

```sh
mkdir -p /data/math-site /data/math-codex-login
chown 10001:10001 /data/math-site /data/math-codex-login
chmod 700 /data/math-site /data/math-codex-login
cp .env.example .env
chmod 600 .env
```

В `.env` задайте (вместо `10.88.0.X` — реальный `ANTONESA_WG_IP`):

```dotenv
DATA_PATH=/data/math-site
CODEX_HOME_PATH=/data/math-codex-login
APP_BIND=10.88.0.X
APP_PORT=8410
FORWARDED_ALLOW_IPS=10.88.0.1
PUBLIC_URL=https://преподавание.я-точно-не-в.рф
COOKIE_SECURE=true
TZ=Europe/Moscow
AI_PROVIDER=codex
AI_MODEL=gpt-6.1-terra
```

`APP_BIND` — только адрес WireGuard; не `0.0.0.0` и не LAN-адрес.
Локально оставьте `APP_BIND=127.0.0.1`, `COOKIE_SECURE=false` и локальный PUBLIC_URL.
Docker публикует только `site`, внутренний порт 8000 → WG-порт 8410;
порты `bot`, `ai`, `ai-egress` не публикуются. Не пробрасывайте 8410 на роутере.

## 3. Секреты и запуск

Токен бота пользователь получает у BotFather и вводит **сам в консоли**:

```sh
./scripts/set-secret.sh TELEGRAM_BOT_TOKEN
docker compose up -d --build
docker compose exec -T site python -m app.cli check-content
```

Скрипт запрашивает токен скрытым `read -s`, атомарно обновляет `.env`,
устанавливает права 600. Значение не попадает в аргументы команды, stdout
или историю shell. Не передавайте секрет вторым аргументом. Скрипт использует
bash и стандартные системные утилиты; Python/jq/пакеты не нужны.
Единственный обязательный внешний секрет — токен Telegram; без него бот ждёт,
а сайт работает. Для ИИ используется `codex login`, API-ключ не нужен.

Если секреты уже хранятся в Trailby, допустим запуск с внедрением окружения:

```sh
trailby secrets run --folder <папка> -- docker compose up -d --build
```

Ту же обёртку используйте при последующих командах, пересоздающих контейнеры.
Не выводите `docker compose config` с рабочими секретами в отчёты или чат.

## 4. Аккаунты с выбранными именами

Подставьте свои логины и имена:

```sh
docker compose exec site python -m app.cli create-tutor --login <логин_репетитора> --name "<Имя репетитора>"
docker compose exec site python -m app.cli create-student --login <логин_ученика> --name "<Имя ученика>" --tutor-login <логин_репетитора>
```

Каждая команда генерирует пароль и показывает его **один раз в консоли**.
При единственном репетиторе `--tutor-login` можно опустить. Для скрытого ввода
своего пароля добавьте `--prompt-password` (два запроса, минимум 10 символов).
В БД сохраняется только Argon2-хеш; в файлы, git и логи пароль не записывается.
Не используйте `create-demo` на сервере. Расписание нового ученика создаётся
автоматически; даты и доступность репетитор меняет в кабинете.

## 5. Codex CLI и ChatGPT

В образе `ai` закреплён `@openai/codex@0.162.0`. В этой версии проверены
`codex exec --sandbox read-only --ephemeral --ignore-user-config --ignore-rules`
и `codex login --device-auth`. Официальный [справочник CLI](https://developers.openai.com/codex/cli/reference)
описывает эти режимы. Используется модель `AI_MODEL`; доступ зависит от аккаунта.
Поддержку модели проверяйте на реальном аккаунте, а не по одному названию.

Создайте **отдельный пустой** каталог логина, принадлежащий 10001:

```sh
mkdir -p /data/math-codex-login
chown 10001:10001 /data/math-codex-login
chmod 700 /data/math-codex-login
```

Укажите этот путь в `.env` как `CODEX_HOME_PATH`. Сначала соберите образ
`math-journal-ai` и остановите только `ai`, чтобы интерактивный вход не пересёкся
с обновлением одноразового refresh-токена. Сайт и бот продолжают работать:

```sh
docker compose build ai
docker compose stop ai
```

Для сервера с upstream-прокси выполните **`docker run`**. Замените
`<EGRESS_NETWORK>`, `<UPSTREAM_PROXY>`, `<CODEX_HOME_PATH>` на значения из `.env`.
Угловые скобки в команде заключены в кавычки, чтобы shell не считал их перенаправлениями:

```sh
docker run --rm -it --user 10001:10001 \
  -e CODEX_HOME=/login -e HOME=/tmp \
  --network '<EGRESS_NETWORK>' -e HTTPS_PROXY='<UPSTREAM_PROXY>' \
  -v '<CODEX_HOME_PATH>:/login:rw' \
  math-journal-ai codex login --device-auth
```

Без upstream-прокси (при прямом доступе к OpenAI), например для серверного
каталога `/data/math-codex-login`:

```sh
docker run --rm -it --user 10001:10001 \
  -e CODEX_HOME=/login -e HOME=/tmp --network bridge \
  -v /data/math-codex-login:/login:rw \
  math-journal-ai codex login --device-auth
```

После успешного входа:

```sh
docker compose up -d ai
```

`docker compose run -v …:rw` не используйте для исправления ro-монтирования:
оно не переопределяет исходное монтирование compose. Отдельный `docker run`
однозначно задаёт пользователя, сеть, прокси и единственный mount `/login:rw`.
Codex покажет адрес и код устройства: пользователь завершает вход в своём браузере.
Не вставляйте коды и содержимое auth-файлов в git, отчёты или чат.
Используйте отдельный вход для сервиса: одноразовый refresh-токен нельзя
одновременно обновлять сервисом и настольным Codex. Никогда не перезаписывайте
существующий `/login/auth.json` старой копией. Если первоначальный засев нужен,
копируйте auth только в пустой каталог при остановленном `ai`.
На Mac **не монтируйте пользовательский `~/.codex` на запись**. Для локальной
проверки используйте временную копию каталога логина в `/tmp`, затем удалите её;
для постоянной работы выполните отдельный device login.
Проверка статуса без раскрытия секретов:

```sh
docker compose exec -T ai codex login status
docker compose exec -T ai python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8001/ready", timeout=5).read().decode())'
docker compose ps ai
```

Контейнер `ai` не получает каталог сайта, SQLite, uploads или исходники заданий.
Сайт передаёт ему только публичный текст задания, правила и историю диалога,
без ключей ответов. Каждый вызов получает пустую временную папку и отдельное
служебное CODEX_HOME в tmpfs с обычным файлом auth.json. Только сервис `ai`
получает `/login:rw`; корень контейнера остаётся read-only, UID/GID — 10001.
До чтения auth сервис берёт межпроцессный `flock` на `/login/.refresh.lock`
и держит его до окончания процесса и сохранения auth. Следующий вызов всегда
читает уже обновлённую пару. Срок JWT не используется как гарантия: refresh
возможен и после 401. Блокировка действует для всех процессов с этим каталогом;
не удаляйте lock-файл и не запускайте параллельно другие Codex с этим входом.

После завершения, ошибки, таймаута или отмены процесса изменённый auth проверяется
как JSON с учётными данными и сохраняется в `/login/auth.json` через временный
файл 0600, fsync и атомарный rename. Это работает и если Codex сам заменяет
auth.json через rename. Неизменившийся файл не записывается. Более старая дата
last_refresh или изменение постоянного auth извне запрещают обратную запись;
повреждённый runtime-auth также не заменит постоянный файл.
Пользовательский config, правила, MCP, плагины и hooks не загружаются.
Shell/unified_exec, браузерные и другие опасные инструменты выключены флагами
проверенной схемы конфигурации. Sandbox read-only включён; обход sandbox не используется.

У `ai` только внутренние Docker-сети. Наружу можно выйти через `ai-egress`,
который разрешает CONNECT:443 только к `chatgpt.com`, `api.openai.com`,
`auth.openai.com`. Секретов и тома логина у прокси нет. Порты `ai` не публикуются.
`AI_CONCURRENCY=1` по умолчанию: следующий запрос получает понятный статус занятости.
Значение больше 1 допускает дополнительные запросы, ожидающие flock, но сами
процессы Codex всё равно выполняются последовательно для надёжности refresh.
Общий лимит 60 секунд включает ожидание flock; при таймауте процесс прерывается
целиком с дочерними процессами, затем сохраняется обновлённый auth.

`GET /ready` возвращает `logged_in` (проверка `codex login status` без сети),
`last_success` (UTC) и `last_error_category` без содержимого токенов или stderr.
Последние успех и категория ошибки хранятся в памяти процесса и сбрасываются
при его перезапуске. При известном отказе refresh статус входа остаётся ложным
до изменения auth или успешного вызова, даже если CLI видит локальный файл входа.
HTTP 200 означает готовность, 503 — проблему входа; healthcheck проверяет `/ready`.
Проверка локального входа не гарантирует доступность модели или сети.

Ошибки `refresh_token_reused`, `invalid_grant`, 401 и «not logged in» получают
понятную категорию в журнале `ai`. При таком ответе сайт ставит репетитору
уведомление в outbox бота с командой входа выше (не чаще раза в местные сутки,
с дедупликацией в БД). Ученику показывается: «Помощник временно недоступен,
напиши репетитору». Для повторного входа остановите `ai` и выполните `docker run`
из этого раздела; после входа запустите `ai` и проверьте `/ready`.
Работа сайта, сдача дней и фото от ИИ не зависят.
`AI_PROVIDER=openai` сохраняет Responses API; `OPENAI_API_KEY` передаётся только сайту.
`AI_PROVIDER=off` полностью отключает запросы ИИ. Лимит сообщений задаётся
`AI_DAILY_LIMIT`, уровни 1–4 сохраняются в chats.hint_level и видны в сводке дня.

## Сервер без прямого доступа к Telegram/OpenAI

Если Telegram недоступен напрямую или OpenAI блокирует регион сервера,
используйте существующий HTTP(S)-прокси во внешней Docker-сети. Сеть и прокси
создаёт и обслуживает администратор отдельно; Compose их не создаёт и не удаляет.
Прокси должен разрешать CONNECT к нужным адресам на порту 443. Сеть может быть
`internal: true`: сам upstream при этом должен иметь рабочий маршрут наружу.

Для адреса `http://egress:3128` и сети `vpn-egress` добавьте в `.env` точные строки
(в другой установке замените адрес и имя сети):

```dotenv
UPSTREAM_PROXY=http://egress:3128
EGRESS_NETWORK=vpn-egress
COMPOSE_FILE=docker-compose.yml:docker-compose.override.yml:docker-compose.egress.yml
```

Имя `egress` должно разрешаться внутри указанной сети. Затем выполните:

```sh
docker network inspect --format '{{.Name}} internal={{.Internal}}' vpn-egress
docker compose up -d --build
docker compose exec -T bot python -c 'import os; from app.bot import Telegram; Telegram(os.environ["TELEGRAM_BOT_TOKEN"]).call("getMe"); print("Telegram getMe: OK")'
docker compose exec -T ai codex login status
```

Проверка `getMe` использует клиент самого бота и выводит только результат,
без токена, URL запроса и тела ответа. При ошибке выводится исключение
`DeliveryError` без сетевых подробностей. Для проверки ИИ задайте вопрос
в открытом задании ученика и проверьте CONNECT в журнале upstream-прокси.
Если нужен вход Codex, используйте `docker run` из раздела 5 с внешней сетью
и upstream-прокси из `.env`. Для сборки и запуска используйте обычный
`docker compose`: явный `-f docker-compose.yml` отключает надстройку из `.env`.

Маршруты: `bot → upstream → Telegram` и
`ai → ai-egress → upstream → OpenAI/ChatGPT/auth`.
Бот явно передаёт `UPSTREAM_PROXY` в `httpx.Client`, сохраняет прежние таймауты
и повторы; локальные `localhost`, loopback, `site`, `ai`, `ai-egress` обходят
прокси. Эти же адреса перечислены в `NO_PROXY` надстройки.
`ai-egress` сначала проверяет точный allowlist и порт 443, затем выполняет
CONNECT к upstream (для `https://` — с проверкой его TLS-сертификата).
При отказе upstream прямого обходного подключения нет. `ai` получает только
прежний прокси `ai-egress`, остаётся в двух внутренних сетях и не подключается
к внешней сети upstream. Порты прокси не публикуются.

После успешной проверки локальный серверный `compose.server.yml` можно удалить:
его подключения заменяет надстройка из репозитория. Локально на Mac оставьте
`UPSTREAM_PROXY=` и `EGRESS_NETWORK=` пустыми, удалите строку `COMPOSE_FILE`
и выполните `docker compose up -d`: вернётся обычный прямой выход.
При пустом `UPSTREAM_PROXY` оба клиента работают напрямую; надстройка нужна
только для подключения к внешней сети.

## 6. Telegram: /help и доверенные чаты

После запуска бота отправьте ему **`/help`** в личке или в добавленной группе.
Команда отвечает в любом чате ровно тремя строками: ID, тип (группа/личный)
и указание вписать ID в `TELEGRAM_ALLOWED_CHATS` в `.env`.
Она не раскрывает учеников, статусы, ссылки или другие доверенные ID.
В группе используйте `/help@ИмяБота`, если обычная `/help` не дошла.
Privacy mode отключать не требуется: явно адресованные боту команды доступны
при включённом режиме ([Telegram](https://core.telegram.org/bots/features#privacy-mode)).
Бот регистрирует `/help` и `/status` в меню команд и игнорирует суффикс другого бота.

Введите список обычным вводом:

```sh
./scripts/set-secret.sh TELEGRAM_ALLOWED_CHATS
# На запрос: tutor:-100123,student:456
docker compose up -d bot
```

Можно указать несколько чатов каждой роли. `student` необязателен.
Роль `tutor` получает разминку, режим, сдачу дня с самооценкой, напоминания
и недельную сводку; `student` — **только напоминание о неначатом дне**,
со ссылкой на `/day/…`. Привязка одного ученического чата предполагает одного ученика.
В доверенном чате репетитора **`/status`** показывает назначенные на сегодня дни,
начат/сдан, разминку (не начата/начата/завершена/пропущена) и режим.
`/start` подтверждает подключение только в доверенных чатах.
В недоверенном чате бот отвечает **только на `/help`**.

Для добавления, замены или удаления чата повторите две команды выше;
пересборка и перезапуск сайта не нужны. Пустой список отключает уведомления.
Сайт записывает события по ролям, бот выбирает адресатов по своему актуальному
окружению. Перед каждой отправкой, включая повторы старой очереди, проверяется
текущее разрешение; сообщения исключённому чату помечаются `ChatNotAllowed`.
Уже доставленные уведомления повторно новым чатам не рассылаются.

Время `NOTIFY_REMINDER_TIME=20:00`, `NOTIFY_WEEKLY=sun 19:00` трактуется в TZ.
Outbox хранится в SQLite; событие фиксируется в транзакции сдачи дня.
Ключ `event_key + chat_id` подавляет дубли; короткая транзакция захватывает
сообщение на две минуты, запрос к Telegram не блокирует БД сайта.
После ошибок отправка повторяется с учётом `retry_after`; токен и URL API
в логи не выводятся. Telegram не поддерживает ключ идемпотентности sendMessage:
при падении после доставки, до фиксации результата, возможен единичный дубль.

## 7. dc-bridge: Caddy и HTTPS

Готовый блок — [deploy/caddy/math.caddy](deploy/caddy/math.caddy).
На **dc-bridge**, сохранив существующие сайты, сделайте копию
`/etc/caddy/Caddyfile` и добавьте туда блок. В нём замените
`{$ANTONESA_WG_IP}` на реальный WG-IPv4 antonesa. Домен в Caddy — punycode.
Альтернатива: переменная `ANTONESA_WG_IP` в окружении службы caddy и процесса
`caddy validate`; export только в интерактивном shell для reload недостаточен.
`.env` на antonesa в dc-bridge не передаётся.

```sh
cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-math
# Добавьте блок и подставьте адрес; затем:
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl reload caddy
curl -I 'https://преподавание.я-точно-не-в.рф/health'
```

Ожидается HTTP 200. Если curl сборки не поддерживает кириллические домены,
используйте тот же адрес с punycode из шага 1. Дополнительно откройте сайт,
войдите обоими аккаунтами, загрузите фото и проверьте Secure-cookie в браузере.
На dc-bridge `curl -I http://10.88.0.X:8410/health` проверяет WG-доступ;
на antonesa `ss -ltn 'sport = :8410'` должен показывать только WG-адрес.

Caddy перезаписывает X-Forwarded-For адресом клиента, сохраняет Host и задаёт
X-Forwarded-Proto. Uvicorn доверяет этим заголовкам **только от 10.88.0.1**;
лимит входа и access-log используют уже проверенный `request.client.host`,
приложение не читает X-Forwarded-For напрямую. Не задавайте `FORWARDED_ALLOW_IPS=*`
или всю Docker/WG-подсеть. Справочники: [Uvicorn](https://uvicorn.dev/settings/),
[Caddy reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).

Предел тела **100MB** установлен в Caddy и приложении; на фото — **8 МиБ**,
на день — **10 фото** (одним запросом до 80 МиБ плюс multipart).
Тип/декодирование изображения, доступ и общий счётчик проверяет приложение.
Не задавайте внешний таймаут ответа менее 70 секунд для ИИ.

Повторяемая локальная проверка: `./scripts/check-proxy.sh`. Она создаёт Caddy
с `tls internal` и отдельный сайт на временном томе, проверяет HTTPS-вход,
cookie, редиректы, 8 МиБ и 10 фото, лимит 100MB и подмену IP, затем удаляет
контейнеры/сеть/том. Рабочие `.env` и данные не используются.

## 8. Обновление и откат

Перед обновлением сохраните текущий commit (`git rev-parse HEAD`) и полную
резервную копию из следующего раздела. Затем из корня проекта на antonesa:

```sh
git pull && docker compose up -d --build
docker compose exec -T site python -m app.cli check-content
curl -I 'https://преподавание.я-точно-не-в.рф/health'
```

При откате кода выполните `git switch --detach <предыдущий_commit>` и
`docker compose up -d --build`, затем проверьте health и вход.
Текущая миграция добавляет nullable-колонку `outbox.audience` и сохраняет данные.
Старая версия бота не понимает новые очереди по ролям: при откате за эту миграцию
оставьте bot остановленным до возврата совместимой версии либо восстановите
полную копию до обновления. Не запускайте старый worker на новой очереди.
Если требуется откат данных, остановите site/bot, восстановите БД и uploads
из одной полной копии, сохраните текущие данные отдельно. Ввод после снимка
в восстановленную БД автоматически не переносится. Не используйте `down -v`.
При проблеме Caddy верните `/etc/caddy/Caddyfile.before-math`, выполните validate
и reload. Сам откат на сервере выполняет пользователь.

## Резервные копии и восстановление

Сайт ежедневно создаёт SQLite Backup API-снимок в
`DATA_PATH/backups/math-YYYY-MM-DD.sqlite3`, хранит 30 ежедневных копий.
Для полной резервной копии нужны **и БД, и uploads**. RAID защищает от отказа
диска; отдельная копия вне массива нужна для восстановления после удаления/сбоя.
Пример согласованного локального архива на том же RAID (дополнительно перенесите
его в своё независимое хранилище):

```sh
docker compose stop site bot
docker compose run --rm --no-deps site python -m app.cli backup
docker compose run --rm --no-deps --entrypoint python site -c '
from app.config import DATA
import tarfile
from datetime import datetime
p=DATA/"backups"/("full-"+datetime.now().strftime("%Y%m%dT%H%M%S")+".tar.gz")
with tarfile.open(p,"w:gz") as archive:
    archive.add(DATA/"math.sqlite3",arcname="math.sqlite3")
    if (DATA/"uploads").exists(): archive.add(DATA/"uploads",arcname="uploads")
print(p)
'
docker compose up -d site bot
```

Для восстановления дневной БД:

```sh
./site/scripts/restore.sh /data/backups/math-YYYY-MM-DD.sqlite3
```

Скрипт останавливает site/bot, проверяет снимок и сохраняет `before-restore-*`
в той же папке, затем поднимает сервисы. Фото берутся из соответствующей полной
копии. Восстановление старой БД возвращает и состояние outbox: уже полученные
сообщения после отката БД могут прийти повторно.

Секреты `.env`, `.local-test-credentials`, auth-файлы, SQLite, логи и `_private/`
игнорируются git. Не подключайте корень проекта целиком к runtime-сайту:
Compose монтирует только нужные учебные каталоги.

## Перенос прежней установки (если нужен)

### Старый том `math_site_data`

Остановите **только старый сайт**, чтобы зафиксировать фото и БД на одном
моменте. Не удаляйте том и не используйте `docker compose down -v`.
В старой установке это `site-app-1`; проверьте имя перед выполнением:

```sh
docker stop site-app-1
docker compose build site
mkdir -p .data  # только для локального DATA_PATH
./scripts/migrate-data.sh
```

Скрипт отказывается работать с непустым DATA_PATH. Старый том подключается
только для чтения. Файлы SQLite с WAL копируются во временный каталог назначения;
SQLite Backup API создаёт согласованную новую БД. Копируются uploads и backups,
проверяются integrity_check, число пользователей и наличие каждого фото.
Исходный том сохраняется для отката. Скрипт работает от uid 10001;
назначение должно быть доступно этому uid. После успешного переноса:

```sh
docker compose -f docker-compose.yml up -d --build
docker compose -f docker-compose.yml exec -T site python -m app.cli check-content
```

Откройте фото в кабинете репетитора и проверьте демо/рабочие аккаунты.
При откате остановите новые `site` и `bot`, затем запустите прежний контейнер.
Данные, введённые после миграции, автоматически в старый том не возвращаются.
