"""What a box tells and what can go wrong, whichever interface it speaks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

MODE_TV = "tv"
MODE_RADIO = "radio"

# The name of the refusal for a channel the box does not have.
NO_SUCH_CHANNEL = "no-such-channel"


class NeutrinoError(Exception):
    """Base class of everything the client raises."""

    # The answer was not one of the interface that was asked. The box may
    # run other software than when it was looked at last.
    foreign = False


class NeutrinoConnectionError(NeutrinoError):
    """The box did not answer."""


class NeutrinoAuthError(NeutrinoError):
    """The box asks for a user name and password, or refused the ones sent."""


class NeutrinoPasswordChangeError(NeutrinoAuthError):
    """The box still uses its first password and lets nobody in with it."""


class NeutrinoResponseError(NeutrinoError):
    """The box answered, but not with what the request needs."""

    def __init__(
        self, message: str, status: int | None = None, code: str | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        # The name the box gives its refusal, such as "box-in-standby".
        self.code = code


class NeutrinoRefusedError(NeutrinoResponseError):
    """The box understood a command and answered that it will not do it."""


class NeutrinoHostError(NeutrinoResponseError):
    """The box does not answer under the name it was asked by."""


class NeutrinoBusyError(NeutrinoResponseError):
    """The box takes no sign-in for the moment."""


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """What a box tells about itself."""

    vendor: str | None
    model: str | None
    arch: str | None
    mac: str | None
    software: str | None
    image: str | None
    # The hardware addresses of all its network cards, where the box lists
    # them: whichever of them is in use, it is the same box.
    macs: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        """Return a name for the box, such as "AX HD60"."""
        return " ".join(part for part in (self.vendor, self.model) if part) or (
            "Neutrino"
        )


@dataclass(frozen=True, slots=True)
class Bouquet:
    """A channel group. The number is the one the box lists it under."""

    number: int
    name: str
    radio: bool = False


@dataclass(frozen=True, slots=True)
class Channel:
    """A TV or radio channel. The logo is a path on the box."""

    id: str
    name: str | None
    number: int | None = None
    logo: str | None = None
    radio: bool = False


@dataclass(frozen=True, slots=True)
class Event:
    """A programme guide entry of the running channel.

    /api/v1 gives the moments a programme starts and ends. /control/ gives a
    clock string and whole minutes instead, without a date.
    """

    title: str
    subtitle: str | None = None
    description: str | None = None
    start_clock: str | None = None
    duration_min: int | None = None
    elapsed_min: int | None = None
    start: datetime | None = None
    end: datetime | None = None


@dataclass(frozen=True, slots=True)
class State:
    """A snapshot of what the box is doing.

    In standby only `standby` and `recording` are read; the rest is None.
    """

    standby: bool
    recording: bool | None = None
    mode: str | None = None
    volume: int | None = None
    muted: bool | None = None
    channel: Channel | None = None
    current: Event | None = None
    next: Event | None = None
    signal: int | None = None
    snr: int | None = None
    ber: int | None = None


def as_int(value: Any) -> int | None:
    """Return a number the box sent as text, None if it is none."""
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def as_text(value: Any) -> str | None:
    """Return a text the box sent, None if it is empty."""
    text = str(value).strip() if value is not None else ""
    return text or None


def as_list(value: Any) -> list[Any]:
    """Return a list from a JSON answer, empty if it is not a list."""
    return value if isinstance(value, list) else []
