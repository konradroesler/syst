"""A small Telegram bot client on the standard library.

Only private messages from the user's own account are obeyed. The token is part of every address,
so errors are re-raised without the original exception.
"""

import http.client
import json
import stat
import urllib.error
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import msgspec

from trading.approval.chat import (
    ChatUnavailableError,
    Ignored,
    Reply,
    Resume,
    Stop,
    Update,
)
from trading.config.settings import load

_TIMEOUT_SECONDS = 10


class TelegramAccess(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    token: str
    user_id: int

    def __repr__(self) -> str:
        return "TelegramAccess(hidden)"


def load_access(path: Path) -> TelegramAccess:
    """Read token and account from a file outside the repository that only its owner can read."""
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise PermissionError(f"other users can read {path}: chmod 600 it")
    return load(path, TelegramAccess)


class Telegram:
    def __init__(self, access: TelegramAccess, base_url: str = "https://api.telegram.org") -> None:
        self._access = access
        self._base_url = base_url

    def receive(self, after: int | None) -> Sequence[Update]:
        parameters: dict[str, Any] = {"allowed_updates": ["message", "callback_query"]}
        if after is not None:
            parameters["offset"] = after + 1
        try:
            return [
                Update(int(update["update_id"]), self._understand(update))
                for update in self._call("getUpdates", parameters)
            ]
        except (TypeError, KeyError, ValueError):
            raise ChatUnavailableError("getUpdates: unexpected answer") from None

    def send(self, text: str, proposal_id: str | None = None) -> None:
        parameters: dict[str, Any] = {"chat_id": self._access.user_id, "text": text}
        if proposal_id is not None:
            buttons = [
                {"text": "Approve", "callback_data": f"approve:{proposal_id}"},
                {"text": "Reject", "callback_data": f"reject:{proposal_id}"},
            ]
            parameters["reply_markup"] = {"inline_keyboard": [buttons]}
        self._call("sendMessage", parameters)

    def _understand(self, update: dict[str, Any]) -> Stop | Resume | Reply | Ignored:
        if query := update.get("callback_query"):
            if query.get("from", {}).get("id") != self._access.user_id:
                return Ignored("button pressed by another account")
            match str(query.get("data", "")).split(":"):
                case ["approve", proposal_id]:
                    return Reply(proposal_id, approved=True)
                case ["reject", proposal_id]:
                    return Reply(proposal_id, approved=False)
            return Ignored("unknown button")
        message = update.get("message", {})
        sender, chat = message.get("from", {}).get("id"), message.get("chat", {}).get("id")
        if sender != self._access.user_id or chat != self._access.user_id:
            return Ignored("not a private message from the allowed account")
        match str(message.get("text", "")).strip().lower():
            case "/stop":
                return Stop()
            case "/resume":
                return Resume(datetime.fromtimestamp(message["date"], tz=UTC))
        return Ignored("not a command")

    def _call(self, method: str, parameters: dict[str, Any]) -> Any:  # noqa: ANN401
        request = urllib.request.Request(
            f"{self._base_url}/bot{self._access.token}/{method}",
            data=json.dumps(parameters).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            raise ChatUnavailableError(f"{method}: HTTP status {error.code}") from None
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise ChatUnavailableError(f"{method}: {type(error).__name__}") from None
        if not isinstance(answer, dict) or not answer.get("ok") or "result" not in answer:
            raise ChatUnavailableError(f"{method}: refused by Telegram")
        return answer["result"]
