"""Two doors: a private file socket for Claude Code's hooks, and an encrypted one for the phone."""

import os
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

from .hub import Refused
from .secure import Rejected

BIGGEST = 64 * 1024


def serve_hooks(hub, path):
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                hub.handle(self.request)
            except (OSError, ValueError, AttributeError, TypeError) as e:
                print("A hook went wrong:", type(e).__name__, file=sys.stderr)

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True
        request_queue_size = 64

    if os.path.exists(path):
        os.unlink(path)
    old = os.umask(0o177)  # Only this user may connect.
    try:
        server = Server(path, Handler)
    finally:
        os.umask(old)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def phone_server(service, channel, address, port):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def log_message(self, *a):
            pass

        def _send(self, code, text=""):
            data = text.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send(200 if self.path == "/health" else 404)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = -1
            if self.path != "/v1" or not 0 < size <= BIGGEST:
                self.close_connection = True
                return self._send(404)
            try:
                request, nonce = channel.open(self.rfile.read(size).decode("ascii", "replace"))
            except Rejected:
                return self._send(403)
            try:
                status, body = 200, service.handle(request)
            except Refused as e:
                status, body = 400, {"error": str(e)}
            except Exception as e:
                print("A request went wrong:", type(e).__name__, e, file=sys.stderr)
                status, body = 500, {"error": "Something went wrong on your computer."}
            self._send(200, channel.seal(nonce, status, body))

    class Server(ThreadingHTTPServer):
        def server_bind(self):
            """Without looking up this computer's name, as macOS may then ask about finding devices on the network."""
            TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address[:2]

        daemon_threads = True

    return Server((address, port), Handler)


def serve_phone(service, channel, addresses, port):
    """Listens on each address, and keeps trying: Tailscale may start after this does."""
    def one(address):
        said = False
        while True:
            try:
                server = phone_server(service, channel, address, port)
            except OSError as e:
                if not said:
                    print(f"Waiting for {address}:{port} ({e.strerror})", file=sys.stderr, flush=True)
                said = True
                time.sleep(10)
                continue
            print(f"Listening on {address}:{port}", flush=True)
            server.serve_forever()
    for address in addresses:
        threading.Thread(target=one, args=(address,), daemon=True).start()
