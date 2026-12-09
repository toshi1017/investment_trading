"""
Shared application settings, logging and small I/O helpers.

- Secrets (LINE / Discord tokens) are read from environment variables or a local `.env`
  file (never committed; see `.env.example`).
- Server binding defaults to localhost with debug disabled for safety.
"""

import json
import logging
import os
import re
import tempfile
import threading
from logging.handlers import TimedRotatingFileHandler

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - python-dotenv is listed in requirements.txt
    load_dotenv = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, '.env')
LOG_DIR = os.path.join(BASE_DIR, 'logs')
LOG_OLD_DIR = os.path.join(LOG_DIR, 'old')

if load_dotenv is not None:
    load_dotenv(ENV_PATH)


def env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ('1', 'true', 'yes', 'on')


APP_HOST = os.getenv('APP_HOST', '127.0.0.1')
APP_PORT = int(os.getenv('APP_PORT', '5000'))
APP_DEBUG = env_bool('APP_DEBUG', False)

# Environment variable names for secrets
SECRET_ENV_KEYS = {
    'line_bot_token': 'LINE_BOT_TOKEN',
    'line_bot_user_id': 'LINE_BOT_USER_ID',
    'line_notify_token': 'LINE_NOTIFY_TOKEN',
    'discord_webhook_url': 'DISCORD_WEBHOOK_URL',
}


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
_logging_lock = threading.Lock()
_logging_configured = False
_ARCHIVE_LOG_RE = re.compile(r'^app_\d{8}\.log$')


class DailyArchiveFileHandler(TimedRotatingFileHandler):
    """Write active logs to `logs/app.log` and archive rotated files to `logs/old/app_YYYYMMDD.log`."""

    def __init__(self, filename: str, archive_dir: str, backupCount: int = 30, encoding: str = 'utf-8'):
        self.archive_dir = archive_dir
        os.makedirs(os.path.dirname(filename), exist_ok=True)
        os.makedirs(archive_dir, exist_ok=True)
        super().__init__(filename, when='midnight', interval=1, backupCount=backupCount, encoding=encoding)
        self.suffix = '%Y%m%d'
        self.namer = self._archive_namer
        self.rotator = self._archive_rotator

    def _archive_namer(self, default_name: str) -> str:
        # default_name is e.g. ".../logs/app.log.20261206"
        date_str = default_name.rsplit('.', 1)[-1]
        return os.path.join(self.archive_dir, f'app_{date_str}.log')

    def _archive_rotator(self, source: str, dest: str) -> None:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(source):
            os.replace(source, dest)

    def getFilesToDelete(self):
        if not os.path.isdir(self.archive_dir):
            return []
        result = [
            os.path.join(self.archive_dir, fn)
            for fn in os.listdir(self.archive_dir)
            if _ARCHIVE_LOG_RE.match(fn)
        ]
        if len(result) < self.backupCount:
            return []
        result.sort()
        return result[:len(result) - self.backupCount]


def get_logger(name: str) -> logging.Logger:
    """Return a logger that writes to console and daily-archived file (logs/app.log -> logs/old/app_YYYYMMDD.log)."""
    global _logging_configured
    with _logging_lock:
        if not _logging_configured:
            os.makedirs(LOG_DIR, exist_ok=True)
            os.makedirs(LOG_OLD_DIR, exist_ok=True)
            fmt = logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s')
            root = logging.getLogger('smart_shield')
            root.setLevel(logging.INFO)
            fh = DailyArchiveFileHandler(
                os.path.join(LOG_DIR, 'app.log'),
                archive_dir=LOG_OLD_DIR,
                backupCount=30,
                encoding='utf-8',
            )
            fh.setFormatter(fmt)
            sh = logging.StreamHandler()
            sh.setFormatter(fmt)
            root.addHandler(fh)
            root.addHandler(sh)
            root.propagate = False
            _logging_configured = True
    return logging.getLogger(f'smart_shield.{name}')


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------
def atomic_write_json(path: str, data) -> None:
    """Write JSON atomically (temp file + rename) so a crash never leaves a half-written file."""
    directory = os.path.dirname(path) or '.'
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.tmp_', suffix='.json')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def mask_secret(value: str) -> str:
    """Mask a secret for display: keep only the last 4 characters."""
    if not value:
        return ''
    if len(value) <= 8:
        return '****'
    return '****' + value[-4:]


def is_masked(value: str) -> bool:
    return isinstance(value, str) and value.startswith('****')
