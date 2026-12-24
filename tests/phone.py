"""The phone's half of the encryption, for tests: what src/pkjs/secure.js does."""

import itertools
import json
import os
import time
import urllib.request

from claude_sessions import secure
from nacl.bindings import crypto_secretbox, crypto_secretbox_open


class Phone:
    count = itertools.count()

    def __init__(self, url, key):
        self.url, self.secret = url, bytes.fromhex(key)

    def up(self):
        try:
            return urllib.request.urlopen(self.url + "/health", timeout=2).status == 200
        except OSError:
            return False

    def seal(self, request, t=None):
        text = json.dumps({**request, "t": t or time.time(), "n": next(self.count)}).encode()
        text += b" " * (-len(text) % 512)
        nonce = os.urandom(24)
        return (nonce + crypto_secretbox(text, nonce, secure._derive(self.secret, b"request"))).hex(), nonce.hex()

    def post(self, wire):
        with urllib.request.urlopen(self.url + "/v1", wire.encode(), timeout=40) as r:
            return r.read().decode()

    def ask(self, request, fine=True):
        wire, nonce = self.seal(request)
        raw = bytes.fromhex(self.post(wire))
        answer = json.loads(crypto_secretbox_open(raw[24:], raw[:24], secure._derive(self.secret, b"answer")))
        assert answer["re"] == nonce
        assert not fine or answer["status"] == 200, answer
        return answer["body"]
