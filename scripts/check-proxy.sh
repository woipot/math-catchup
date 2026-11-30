#!/usr/bin/env bash
# Disposable local HTTPS integration check; never uses the project's .env/data.
set -euo pipefail
cd "$(dirname "$0")/.."
qa_name="math-proxy-qa-$$"
qa_dir=$(mktemp -d)
cleanup() {
  docker rm -fv "$qa_name-caddy" "$qa_name-site" >/dev/null 2>&1 || true
  docker network rm "$qa_name" >/dev/null 2>&1 || true
  docker volume rm "$qa_name-data" >/dev/null 2>&1 || true
  rm -rf "$qa_dir"
}
trap cleanup EXIT
docker build -q -t math-journal-dc-qa:local ./site >/dev/null
docker network create "$qa_name" >/dev/null
docker volume create "$qa_name-data" >/dev/null
cat >"$qa_dir/Caddyfile" <<'CADDY'
{
    admin off
    skip_install_trust
}
localhost, proxy-qa {
    tls internal
    encode zstd gzip
    request_body {
        max_size 100MB
    }
    reverse_proxy site-qa:8000 {
        header_up X-Forwarded-For {client_ip}
        lb_try_duration 5s
    }
}
CADDY
docker run --rm -e ANTONESA_WG_IP=10.88.0.2 \
  -v "$PWD/deploy/caddy/math.caddy:/etc/caddy/Caddyfile:ro" \
  caddy:2 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker run -d --name "$qa_name-caddy" --network "$qa_name" --network-alias proxy-qa \
  -p 127.0.0.1::443 -v "$qa_dir/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2 >/dev/null
qa_proxy_ip=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$qa_name-caddy")
docker run -d --name "$qa_name-site" --network "$qa_name" --network-alias site-qa \
  --read-only --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=128m,mode=1777 \
  -e FORWARDED_ALLOW_IPS="$qa_proxy_ip" -e COOKIE_SECURE=true -e AI_PROVIDER=off \
  -e PUBLIC_URL=https://преподавание.я-точно-не-в.рф -e CONTENT_ROOT=/content \
  -v "$qa_name-data:/data" -v "$PWD/2026-12_Декабрь:/content/2026-12_Декабрь:ro" \
  -v "$PWD/Диагностика:/content/Диагностика:ro" \
  math-journal-dc-qa:local >/dev/null
qa_port=$(docker port "$qa_name-caddy" 443/tcp | cut -d: -f2)
for attempt in {1..60}; do
  if curl --silent --fail --insecure "https://localhost:$qa_port/health" >/dev/null; then break; fi
  if [[ $attempt == 60 ]]; then exit 1; fi
  sleep 1
done
curl --silent --show-error --fail --insecure -I "https://localhost:$qa_port/health" | head -n 1
docker run --rm --network "$qa_name" -e CONTENT_ROOT=/content -e DATA_DIR=/data -e PYTHONPATH=/app \
  -v "$qa_name-data:/data" -v "$PWD/2026-12_Декабрь:/content/2026-12_Декабрь:ro" \
  -v "$PWD/Диагностика:/content/Диагностика:ro" \
  -v "$PWD/scripts/proxy-check.py:/qa/proxy-check.py:ro" \
  math-journal-dc-qa:local python /qa/proxy-check.py
if docker logs "$qa_name-site" 2>&1 | rg -q '198\.51\.100\.99'; then
  printf 'FAIL: forged IP appeared in access log\n' >&2; exit 1
fi
printf 'PASS: forged X-Forwarded-For absent from access logs; cleanup follows\n'
