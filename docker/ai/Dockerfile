FROM node:22-bookworm-slim
ARG CODEX_VERSION=0.162.0
RUN npm install -g @openai/codex@${CODEX_VERSION} && apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir fastapi==0.121.3 uvicorn==0.38.0 && useradd --uid 10001 --create-home math
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY server.py egress.py /service/
USER math
WORKDIR /tmp
CMD ["uvicorn", "server:app", "--app-dir", "/service", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
