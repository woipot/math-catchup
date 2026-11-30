FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-liberation fonts-liberation2 poppler-utils && rm -rf /var/lib/apt/lists/*
COPY docker/pdf/requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt && useradd --uid 10001 --create-home math
ENV PDF_CONTAINER=1 CHROME_BIN=/usr/bin/chromium PDF_FONT_DIR=/usr/share/fonts/truetype/liberation2 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /project
USER math
ENTRYPOINT ["python", "scripts/pdf.py"]
CMD ["all"]
