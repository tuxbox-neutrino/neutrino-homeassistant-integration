"""The HTTP connection to one box.

The module needs aiohttp only, so the clients built on it can be used and
tested without Home Assistant.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import aiohttp
from yarl import URL

from .model import NeutrinoConnectionError, NeutrinoResponseError

DEFAULT_PORT = 80
REQUEST_TIMEOUT = 10
# No box sends answers of this size; something else on the port might.
MAX_ANSWER_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Answer:
    """What the box sent back."""

    status: int
    body: bytes
    content_type: str
    # By their names in lower case.
    headers: Mapping[str, str]
    cookies: Mapping[str, str]

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


async def _read(response: aiohttp.ClientResponse) -> bytes:
    """Read an answer, giving up on one that is too large to be from a box."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.content.iter_chunked(64 * 1024):
        size += len(chunk)
        if size > MAX_ANSWER_BYTES:
            raise NeutrinoResponseError("The answer is too large to be from a box")
        chunks.append(chunk)
    return b"".join(chunks)


class Link:
    """Sends requests to one box and reads its answers."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int = DEFAULT_PORT
    ) -> None:
        self.session = session
        self.host = host
        self.port = port
        address = f"[{host}]" if ":" in host and not host.startswith("[") else host
        self.base_url = f"http://{address}:{port}"

    def url(self, path_and_query: str) -> URL:
        """Return the address of a path on the box, which is already encoded."""
        return URL(f"{self.base_url}{path_and_query}", encoded=True)

    async def request(
        self,
        method: str,
        path_and_query: str,
        *,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
    ) -> Answer:
        """Send a request and return the answer, whatever its status."""
        try:
            async with self.session.request(
                method,
                self.url(path_and_query),
                headers=headers,
                json=json,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=False,
            ) as response:
                return Answer(
                    status=response.status,
                    body=await _read(response),
                    content_type=response.content_type,
                    headers={
                        name.lower(): value for name, value in response.headers.items()
                    },
                    cookies={
                        name: morsel.value for name, morsel in response.cookies.items()
                    },
                )
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as err:
            raise NeutrinoConnectionError(
                f"No answer from {self.base_url}: {err or type(err).__name__}"
            ) from err
