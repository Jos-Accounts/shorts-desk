"""Every download in the Quran maker waits and tries again when a website is busy.

Import this before anything that uses requests. Sites answer "429 too many requests" now and
then; without this one such answer stopped the whole run.
"""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

WAIT = 2.0   # seconds; doubles after each try, about four minutes in all


class Patient(HTTPAdapter):
    def __init__(self, *a, **k):
        k["max_retries"] = Retry(total=7, backoff_factor=WAIT, backoff_max=90, status_forcelist=(429, 500, 502, 503, 504),
                                 allowed_methods=("GET", "HEAD"), raise_on_status=False)
        super().__init__(*a, **k)


_plain = requests.Session.__init__


def _session(self):
    _plain(self)
    self.mount("https://", Patient())
    self.mount("http://", Patient())


if requests.Session.__init__ is not _session:
    requests.Session.__init__ = _session
