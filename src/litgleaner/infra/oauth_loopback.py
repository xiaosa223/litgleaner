import socket
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer


class OAuthLoopback(HTTPServer):
    allow_reuse_address = False
    timeout = 0.2

    def __init__(self, callback: Callable[[str], bool]) -> None:
        self.callback = callback
        super().__init__(("127.0.0.1", 0), _Callback)

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, vars(socket)["SO_EXCLUSIVEADDRUSE"], 1)
        super().server_bind()

    def get_request(self) -> tuple[socket.socket, object]:
        connection, address = super().get_request()
        connection.settimeout(1)
        return connection, address

    def handle_error(self, request: object, client_address: object) -> None:
        return None


class _Callback(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        server = self.server
        if not isinstance(server, OAuthLoopback):
            return
        host = self.headers.get("Host")
        accepted = host == f"127.0.0.1:{server.server_port}" and server.callback(self.path)
        message = b"Return to LitGleaner to check sign-in." if accepted else b"Invalid callback."
        self.send_response(200 if accepted else 400)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(message)

    def log_message(self, format: str, *args: object) -> None:
        return None
