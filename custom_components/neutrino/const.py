"""Constants of the Neutrino integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "neutrino"

DEFAULT_PORT = 80
DEFAULT_USERNAME = "root"

DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 3600

# Names of the bouquets whose channels make up the source list.
CONF_BOUQUETS = "bouquets"

# What the box told about itself when it was added. Kept in the config entry
# so that the device and its entities exist while the box is switched off.
CONF_ARCH = "arch"
CONF_SOFTWARE = "software"
CONF_VENDOR = "vendor"

# After a command the box needs a moment before it reports the new state.
REFRESH_DELAY = 1.5

# Channel lists and the software version rarely change.
SLOW_REFRESH_INTERVAL = timedelta(hours=1)
# When to ask for them again after the box did not hand them out.
SLOW_RETRY_INTERVAL = timedelta(minutes=5)

# How far the clocks of the box and of Home Assistant may differ for the
# start time the box names to be taken at its word.
CLOCK_TOLERANCE = timedelta(minutes=5)

# How long to wait for the box to enter or leave standby.
STANDBY_POLL_INTERVAL = 0.5
STANDBY_POLL_ATTEMPTS = 20

# How long to wait before opening the event stream of a box again.
EVENTS_RETRY_DELAY = 15
