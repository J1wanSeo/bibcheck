"""Small, polite HTTP cache shared by all sources."""
import hashlib
import os
from pathlib import Path
import threading
import time
import urllib.parse
import urllib.request
from contextvars import ContextVar

DIRECTORY = ContextVar('bibcheck_cache', default=Path('bibcheck/.cache/http'))
_last = {}
FAILED = []   # urls that could not be read in this process; a failed lookup is not an empty answer
_lock = threading.Lock()


def get(url, data=None, cache_dir=None, headers=None):
    """Return decoded response text, caching successes; return None on transport failure."""
    try:
        if isinstance(data, str):
            data = data.encode()
        directory = Path(cache_dir) if cache_dir is not None else Path(DIRECTORY.get())
        key = hashlib.sha256(url.encode() + b'\0' + (data or b'')).hexdigest()
        path = directory / key
        if path.is_file():
            return path.read_text(encoding="utf-8")
        host = urllib.parse.urlsplit(url).hostname or ''
        delay = 3.0 if host.endswith('arxiv.org') else 0.25
        with _lock:
            time.sleep(max(0, delay - (time.monotonic() - _last.get(host, 0))))
            _last[host] = time.monotonic()
        request_headers = {
            'User-Agent': 'bibcheck/0.1',
            'Accept': 'application/sparql-results+json, application/json, text/html;q=0.9',
        }
        request_headers.update(headers or {})
        request_headers['User-Agent'] = 'bibcheck/0.1'
        request = urllib.request.Request(url, data=data, headers=request_headers)
        # The DBLP query service scans every title for a batch; it answers in tens of seconds.
        with urllib.request.urlopen(request, timeout=300 if host == 'sparql.dblp.org' else 45) as response:
            if response.status != 200:
                return None
            body = response.read().decode(response.headers.get_content_charset() or 'utf-8', errors='replace')
        directory.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(key + '.' + str(os.getpid()) + '.' + str(threading.get_ident()) + '.tmp')
        temporary.write_text(body, encoding='utf-8')
        temporary.replace(path)
        return body
    except urllib.error.HTTPError as error:
        # 'No such record' is an answer, not a failed lookup: only other errors leave the entry unchecked.
        if error.code not in (404, 410):
            FAILED.append(url)
        return None
    except Exception:
        FAILED.append(url)
        return None
