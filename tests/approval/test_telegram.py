import json
import threading
import traceback
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from trading.approval.chat import ChatUnavailableError, Ignored, Reply, Resume, Stop
from trading.approval.telegram import Telegram, TelegramAccess, load_access

ACCESS = TelegramAccess(token="123:invented", user_id=42)


class FakeServer(HTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.updates: list[dict[str, Any]] = []
        self.status = 200
        self.body: bytes | None = None


class _Handler(BaseHTTPRequestHandler):
    server: FakeServer

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        self.server.requests.append((self.path, json.loads(self.rfile.read(length))))
        result = self.server.updates if self.path.endswith("getUpdates") else {}
        body = self.server.body or json.dumps({"ok": True, "result": result}).encode()
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[FakeServer]:
    server = FakeServer()
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


@pytest.fixture
def telegram(server: FakeServer) -> Telegram:
    return Telegram(ACCESS, base_url=f"http://127.0.0.1:{server.server_port}")


def message(text: str, *, sender: int = 42, chat: int = 42, number: int = 7) -> dict[str, Any]:
    return {
        "update_id": number,
        "message": {"from": {"id": sender}, "chat": {"id": chat}, "date": 0, "text": text},
    }


def button(data: str, *, sender: int = 42) -> dict[str, Any]:
    return {"update_id": 8, "callback_query": {"id": "q", "from": {"id": sender}, "data": data}}


def test_commands_and_buttons_are_understood(server: FakeServer, telegram: Telegram) -> None:
    server.updates = [
        message("/stop"),
        message(" /Resume "),
        button("approve:abc"),
        button("reject:abc"),
    ]
    assert [update.content for update in telegram.receive(after=6)] == [
        Stop(),
        Resume(datetime(1970, 1, 1, tzinfo=UTC)),
        Reply("abc", approved=True),
        Reply("abc", approved=False),
    ]
    path, request = server.requests[0]
    assert path == "/bot123:invented/getUpdates"
    assert request["offset"] == 7


@pytest.mark.parametrize(
    "update",
    [
        message("/stop", sender=43),
        message("/resume", chat=-100),  # the user, but in a group that others can read
        button("approve:abc", sender=43),
        message("hello"),
        button("something else"),
        {"update_id": 9, "edited_message": message("/resume")["message"]},
        {"update_id": 9, "message": {"text": "/resume"}},  # no sender
    ],
)
def test_everything_else_is_ignored(
    server: FakeServer, telegram: Telegram, update: dict[str, Any]
) -> None:
    server.updates = [update]
    (received,) = telegram.receive(after=None)
    assert received.update_id == update["update_id"]
    assert isinstance(received.content, Ignored)


def test_proposal_has_buttons_that_name_it(server: FakeServer, telegram: Telegram) -> None:
    telegram.send("Buy?", "a" * 20)
    path, request = server.requests[0]
    assert path.endswith("sendMessage")
    assert request["chat_id"] == 42
    (row,) = request["reply_markup"]["inline_keyboard"]
    assert [item["callback_data"] for item in row] == [f"approve:{'a' * 20}", f"reject:{'a' * 20}"]
    telegram.send("Just text")
    assert "reply_markup" not in server.requests[1][1]


@pytest.mark.parametrize(
    ("status", "body"),
    [(500, None), (401, b"{}"), (200, b"not json"), (200, b'{"ok": false}'), (200, b"[]")],
)
def test_failures_do_not_reveal_the_token(
    server: FakeServer, telegram: Telegram, status: int, body: bytes | None
) -> None:
    server.status, server.body = status, body
    with pytest.raises(ChatUnavailableError) as caught:
        telegram.receive(after=None)
    assert "invented" not in "".join(traceback.format_exception(caught.value))


def test_no_connection() -> None:
    with pytest.raises(ChatUnavailableError):
        Telegram(ACCESS, base_url="http://127.0.0.1:1").send("x")


def test_access_file_must_be_private(tmp_path: Path) -> None:
    path = tmp_path / "telegram.toml"
    path.write_text('token = "123:invented"\nuser_id = 42\n')
    path.chmod(0o644)
    with pytest.raises(PermissionError, match="chmod 600"):
        load_access(path)
    path.chmod(0o600)
    assert load_access(path) == ACCESS
    assert "invented" not in repr(ACCESS)
