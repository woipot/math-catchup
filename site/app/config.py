import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv('DATA_DIR', str(ROOT / '.data')))
DATA.mkdir(parents=True, exist_ok=True)
CONTENT_ROOT = Path(os.getenv('CONTENT_ROOT', str(ROOT.parent)))
TIMEZONE = ZoneInfo(os.getenv('TZ', 'Europe/Moscow'))
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
AI_DAILY_LIMIT = int(os.getenv('AI_DAILY_LIMIT', '40'))
OPENAI_MODEL = os.getenv('OPENAI_MODEL', 'gpt-6.1-terra')
MAX_UPLOAD = 8 * 1024 * 1024
MAX_BODY = 100_000_000  # Caddy: 100MB; 10 × 8 MiB plus multipart overhead.
