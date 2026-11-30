#!/usr/bin/env bash
# Only standard shell utilities; values never become command-line arguments.
set +x
set -euo pipefail
umask 077

case "${1:-}" in
  TELEGRAM_BOT_TOKEN|TELEGRAM_ALLOWED_CHATS) key=$1 ;;
  *) printf 'Использование: %s TELEGRAM_BOT_TOKEN|TELEGRAM_ALLOWED_CHATS\n' "$0" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/.."
[[ ! -L .env ]] || { printf '.env не должен быть символической ссылкой\n' >&2; exit 1; }
if [[ $key == TELEGRAM_BOT_TOKEN ]]; then
  IFS= read -r -s -p 'Токен бота: ' value </dev/tty
  printf '\n' >&2
  [[ -n $value && $value != *[!a-zA-Z0-9:_-]* ]] || exit 2
else
  IFS= read -r -p 'Доверенные чаты (tutor:-100123,student:456; пусто — отключить): ' value </dev/tty
  [[ $value != *[!a-zA-Z0-9:,_-]* ]] || exit 2
fi
temporary=$(mktemp .env.tmp.XXXXXX)
trap 'unset value; rm -f "$temporary"' EXIT
found=false
if [[ -f .env ]]; then
  while IFS= read -r line || [[ -n $line ]]; do
    if [[ $line == "$key="* || $line == "export $key="* ]]; then
      if [[ $found == false ]]; then printf "%s='%s'\n" "$key" "$value"; found=true; fi
    else
      printf '%s\n' "$line"
    fi
  done <.env >"$temporary"
fi
if [[ $found == false ]]; then printf "%s='%s'\n" "$key" "$value" >>"$temporary"; fi
chmod 600 "$temporary"
mv -f "$temporary" .env
unset value
