FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TZ=Europe/Moscow
WORKDIR /app
COPY site/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home math && mkdir /data && chown math:math /data
COPY --chown=math:math site/app ./app
COPY --chown=math:math site/tests ./tests
COPY --chown=math:math site/scripts ./scripts
COPY site/pytest.ini .
COPY _src/december/model.py _src/december/generators.py _src/december/specials.py _src/december/content_html.py /engine/
RUN python scripts/sync_engine.py --engine /engine && rm -r /engine
USER math
ENV DATA_DIR=/data CONTENT_ROOT=/content
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS:-127.0.0.1}\""]
