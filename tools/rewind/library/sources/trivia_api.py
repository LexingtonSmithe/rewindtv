"""The Trivia API (the-trivia-api.com, no key; CC BY-NC 4.0, credited on the quiz's page): questions for a tag, 50 at a
time. Each answer is a random sample, so it isn't cached: asking again is how more of a tag's questions are found
(teletext-games design 1). One request at a time with a pause.
"""
import threading
import time
import urllib.parse

from ...store import connect
from .archive import fetch_json

API = "https://the-trivia-api.com/v2/questions"
PAUSE = 1.0
_lock = threading.Lock()
_last = [0.0]


def questions(tag, limit=50):
    """Up to `limit` questions tagged `tag`, in the API's own shape."""
    connect.no_transaction(f"asking The Trivia API for {tag}")
    url = API + "?" + urllib.parse.urlencode({"tags": tag, "limit": limit})
    with _lock:
        wait = PAUSE - (time.monotonic() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            answer = fetch_json(url, 60)
        finally:
            _last[0] = time.monotonic()
    if not isinstance(answer, list):
        raise ValueError(f"The Trivia API gave no list for {tag}")
    return answer
