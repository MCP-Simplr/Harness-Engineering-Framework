"""The check's two kinds of request. Tests and the golden set pass a stand-in with the same methods."""
from __future__ import annotations

import http.client
import json
import os
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit

TIMEOUT_SECONDS = 15
RETRY_DELAYS_SECONDS = (0, 3)  # before each attempt
# Some sites refuse Python's default name.
_USER_AGENT = "Mozilla/5.0 (compatible; store-check)"
_NETWORK_ERRORS = (urllib.error.URLError, http.client.HTTPException, OSError, ValueError)


def _ascii_url(url: str) -> str:
    """urllib only takes ASCII; browsers convert an address like /wiki/Café themselves. ValueError if it can't be."""
    parts = urlsplit(url)
    host = parts.netloc.encode("idna").decode("ascii")
    # "%" stays, so what is already encoded isn't encoded twice.
    return parts._replace(netloc=host, path=quote(parts.path, "/%:@!$&'()*+,;=~"), query=quote(parts.query, "=&%:@/?!$'()*+,;~"),
                          fragment="").geturl()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would send the project key on to wherever a redirect points."""

    def redirect_request(self, *_args, **_kwargs) -> None:
        return None


class HttpClient:
    def page_status(self, url: str) -> int | None:
        """The page's final status after redirects, or None if it can't be reached. A bad first answer is retried."""
        status = None
        for delay in RETRY_DELAYS_SECONDS:
            time.sleep(delay)
            status = self._page_status_once(url)
            if status == 200:
                break
        return status

    @staticmethod
    def _page_status_once(url: str) -> int | None:
        try:
            url = _ascii_url(url)
            request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
        except _NETWORK_ERRORS as error:
            if isinstance(getattr(error, "reason", None), ssl.SSLCertVerificationError):
                return HttpClient._curl_status(url)
            return None

    @staticmethod
    def _curl_status(url: str) -> int | None:
        """Python on Windows misses root certificates that Windows loads on demand; curl there knows them all."""
        curl = shutil.which("curl")
        if not curl:
            return None
        arguments = [curl, "--silent", "--location", "--globoff", "--max-time", str(TIMEOUT_SECONDS), "--user-agent", _USER_AGENT,
                     "--output", os.devnull, "--write-out", "%{http_code}", "--url", url]
        try:
            done = subprocess.run(arguments, capture_output=True, text=True, timeout=TIMEOUT_SECONDS * 2, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return int(done.stdout) if done.returncode == 0 and done.stdout.isdigit() else None

    def get_json(self, url: str, bearer: str) -> tuple[int | None, object]:
        """(status, parsed body or None). The bearer is never sent past this one address."""
        try:
            request = urllib.request.Request(
                url, headers={"Authorization": f"Bearer {bearer}", "User-Agent": _USER_AGENT})
            with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, None
        except _NETWORK_ERRORS:
            return None, None
