"""Healthcheck production-контейнера: GET /health/ к локальному gunicorn.

Host берётся из ALLOWED_HOSTS (первое конкретное имя), иначе Django ответил бы 400
на запрос с недопустимым Host. /health/ исключён из редиректа на HTTPS (settings.py).
"""

import os
import sys
import urllib.request


def _allowed_host() -> str:
    for host in os.environ.get("ALLOWED_HOSTS", "localhost").split(","):
        host = host.strip().lstrip(".")  # ".example.com" разрешает и сам example.com
        if host and host != "*":
            return host
    return "localhost"


def main() -> int:
    url = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/health/"
    request = urllib.request.Request(url, headers={"Host": _allowed_host()})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            return 0 if response.status == 200 else 1
    except OSError:
        return 1


if __name__ == "__main__":
    sys.exit(main())
