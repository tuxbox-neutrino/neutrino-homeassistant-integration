# Neutrino for Home Assistant

<img src="custom_components/neutrino/brand/icon.png" alt="" width="96" align="right">

[Deutsche Fassung](README.de.md)

Bring set-top boxes that run [Neutrino](https://github.com/tuxbox-neutrino)
into [Home Assistant](https://www.home-assistant.io/): see what is on, switch
channels, set the volume, send the box to standby, press any key of the remote
control and show messages on the TV – from dashboards, automations and
scripts.

You can add **as many boxes as you like**. Each one becomes its own device with
its own entities.

Everything runs in your home network. Home Assistant talks directly to the web
server that is built into Neutrino; nothing has to be installed on the box and
no cloud is involved.

## Contents

- [What you get](#what-you-get)
- [What you need](#what-you-need)
- [Install](#install)
- [Add a box](#add-a-box)
- [Entities](#entities)
- [Actions](#actions)
- [Settings](#settings)
- [Examples](#examples)
- [Troubleshooting](#troubleshooting)
- [How it works and what it cannot do](#how-it-works-and-what-it-cannot-do)
- [Development](#development)
- [License](#license)

## What you get

- A **media player** per box: on/standby, volume, mute, the running channel
  with its logo, the running program with its progress, a channel list to
  pick from, next/previous channel, and a media browser with all TV and radio
  bouquets (the channel lists of the box).
- A **remote control** that presses any key on the box.
- **Messages on the TV**, as a popup or as a message that waits to be closed.
- **Sensors** for the channel, the running and the next program, and – if
  you want them – tuner signal values.
- A **recording indicator**, for example to keep automations from switching
  the box off while it records.
- **Buttons** to restart the box or switch it off.

## What you need

- Home Assistant 2026.2 or newer.
- A box running Tuxbox-Neutrino or a compatible fork, switched on or in
  standby, that Home Assistant can reach over your network.
- The address of the box (IP address or host name). The box shows it under
  *Settings → Network*; your router lists it as well. Give the box a fixed
  address in your router, otherwise Home Assistant loses it when the address
  changes.

The web server of the box is part of Neutrino and is on by default. Whether
you need a login depends on the software of the box:

- A box with **current software** takes commands only after signing in. Have
  the user name (`root` unless you changed it) and the password of its web
  interface ready. A box that still has its first password – the one it came
  with or showed on the TV – needs a password of your own first: open the web
  interface of the box in a browser, sign in and set one.
- A box with **older software** asks for a login only if you protected its
  web server with one.

You do not have to know which of the two you have: the dialog asks for the
login when the box wants one.

## Install

### With the Marketplace (Home Assistant 2026.11 or newer, recommended)

Since 2026.11, Home Assistant comes with its community store built in, the
Marketplace. It installs the integration and tells you about updates.

1. Open **Settings → Marketplace**.
2. Select **Add from link** at the top right.
3. Enter
   `https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration`
   as **GitHub link** and select **Add**. For this, the Marketplace needs a
   connection to GitHub. If it has none yet, it walks you through signing in:
   open the link it shows, enter the code there and approve. The connection
   reads public information only.
4. Open **Neutrino** in the list, select **Install** and confirm with
   **Install**.

Home Assistant loads the integration without a restart and opens the dialog
for your first box right away: continue with step 3 of
[Add a box](#add-a-box). After an update of the integration, restart Home
Assistant; a repair reminds you.

### With HACS (Home Assistant 2026.2 to 2026.10)

[HACS](https://www.hacs.xyz/) installs the integration and tells you about
updates. Once you update Home Assistant to 2026.11 or newer, the Marketplace
takes the integration over from HACS, updates included.

1. Open HACS in Home Assistant.
2. Open the menu with the three dots at the top right and choose
   **Custom repositories**.
3. Enter
   `https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration`
   as repository, choose **Integration** as type and select **Add**.
4. Search for **Neutrino** in HACS, open it and select **Download**.
5. Restart Home Assistant.

### By hand

1. Download this repository:
   [ZIP archive](https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration/archive/refs/heads/master.zip).
2. Copy the folder `custom_components/neutrino` from the archive into the
   folder `custom_components` of your Home Assistant configuration (the folder
   that holds `configuration.yaml`). Create `custom_components` if it does not
   exist. The result is `custom_components/neutrino/manifest.json`.
3. Restart Home Assistant.

With a terminal on the Home Assistant machine, these commands do steps 1 and 2.
They create `custom_components/neutrino` in the current folder and replace an
older copy. Run them in the folder that holds `configuration.yaml`:

```sh
mkdir -p custom_components
wget -O neutrino.tar.gz https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration/archive/refs/heads/master.tar.gz
tar -xzf neutrino.tar.gz --strip-components=2 -C custom_components \
    neutrino-homeassistant-integration-master/custom_components/neutrino
rm neutrino.tar.gz
```

## Add a box

1. In Home Assistant, open **Settings → Devices & services** and select
   **Add integration**.
2. Search for **Neutrino** and select it.
3. Enter the address of the box – its IP address, its host name, or the link
   you open its web interface with. Leave the port at `80` unless you changed
   the port of the box's web server.
4. If the box asks for a login – a box with current software always does –
   a second step asks for the user name and password of its web interface.

<img src="docs/images/add-box-en.png" width="480" alt="The dialog “Add a Neutrino box” with one field for the address and one for the port">

Home Assistant then shows the box as a new device, named after its
manufacturer and model, for example *AX HD60*. You can give it another name and
an area right away.

**Check that it worked:** open the device. The media player shows the channel
the box is tuned to. Change the volume in Home Assistant: the box gets louder
or quieter.

<img src="docs/images/device-en.png" width="320" alt="Device page of a box: media player with volume, remote control, and sensors for channel, program and recording">

### More boxes

Repeat the steps above for every box. Each box is recognized by its network
hardware address, so the same box cannot be added twice, and a box keeps its
entities and history when its IP address changes. A box with current software
is also recognized when it changes from the network cable to its wireless
card.

Two boxes of the same model get the same name at first. Rename the devices –
for example *Living room* and *Bedroom* – so you can tell them apart.

### Changing the address or the login later

Open **Settings → Devices & services → Neutrino**, open the menu of the box
and choose **Reconfigure** to enter a new address. Home Assistant checks that
the same box answers there before it uses the stored login. Where it cannot
check that – the box tells nothing without a login, or names nothing to know
it by – the dialog asks for the user name and password instead.

If the box starts to refuse the stored login – because you changed its
password, or because new software on the box asks for a login where the old
one did not – Home Assistant asks for it by itself: the box shows a notice
under **Settings → Devices & services**, and the dialog behind it takes the
user name and password.

## Entities

The examples below assume a box named *AX HD60*. Entity ids follow the device
name and the language Home Assistant is set to. The ids shown here are those
of an English installation; the device page lists the ids you really have.

| Entity | Example id | What it does |
| --- | --- | --- |
| Media player | `media_player.ax_hd60` | State `playing` while the box shows TV or radio, `on` in other modes, `off` in standby. Volume, mute, channel as source, program title and progress, channel logo, next/previous channel, media browser. |
| Remote | `remote.ax_hd60` | Presses keys. On/off stands for awake/standby. |
| Notify | `notify.ax_hd60` | Shows a message on the TV. |
| Channel | `sensor.ax_hd60_channel` | Name of the running channel. |
| Program | `sensor.ax_hd60_program` | Title of the running program. Attributes: `subtitle`, `description`, `start`, `end`. |
| Next program | `sensor.ax_hd60_next_program` | Title of the program that follows. Attributes: `subtitle`, `description`, `start`, `end`. |
| Recording | `binary_sensor.ax_hd60_recording` | On while the box records, also in standby. |
| Restart | `button.ax_hd60_restart` | Restarts the box. |
| Shut down | `button.ax_hd60_shut_down` | Switches the box off completely. Home Assistant cannot switch it on again. |
| Signal strength, Signal-to-noise ratio, Bit error rate | `sensor.ax_hd60_signal_strength` … | Tuner values. Switched off at first; enable them on the device page if you want them. |

While the box is in standby, the channel and program sensors are `unknown`.
While the box is switched off or not reachable, all entities are
`unavailable`.

## Actions

Besides the usual media player actions (`media_player.turn_on`, `turn_off`,
`volume_set`, `volume_mute`, `media_next_track`, …) these are the ones you will
use most.

### Switch to a channel

```yaml
action: media_player.select_source
target:
  entity_id: media_player.ax_hd60
data:
  source: "ZDF HD"
```

Any channel name the box knows works here, not only the names in the source
list. A box in standby is woken up first.

`media_player.play_media` does the same and also takes the channel id of the
box:

```yaml
action: media_player.play_media
target:
  entity_id: media_player.ax_hd60
data:
  media_content_type: channel
  media_content_id: "ZDF HD"
```

### Press keys of the remote control

```yaml
action: remote.send_command
target:
  entity_id: remote.ax_hd60
data:
  command:
    - menu
    - down
    - ok
  delay_secs: 0.5
```

Keys are written like the names the box uses, with or without the leading
`KEY_`, in upper or lower case: `ok`, `KEY_OK`, `volume up` and
`KEY_VOLUMEUP` all work. Common keys:

| Group | Keys |
| --- | --- |
| Navigation | `up`, `down`, `left`, `right`, `ok`, `home` (the EXIT key), `menu`, `info`, `help` |
| Digits | `0` … `9` |
| Colors | `red`, `green`, `yellow`, `blue` |
| Channels and pages | `pageup`, `pagedown`, `tv`, `radio`, `favorites`, `sat`, `epg`, `text` |
| Sound | `volumeup`, `volumedown`, `mute`, `audio` |
| Playback and recording | `play`, `pause`, `playpause`, `stop`, `rewind`, `forward`, `record`, `next`, `previous` |
| Power | `power` |

Which keys exist depends on the Neutrino build of the box. If the box does
not take a key, the action fails with a message that names the key.

### Show a message on the TV

```yaml
action: neutrino.send_message
target:
  entity_id: notify.ax_hd60
data:
  message: "The washing machine has finished."
  timeout: 15
```

| Field | Meaning |
| --- | --- |
| `message` | The text. Required. |
| `timeout` | Seconds until the message disappears. Without it the box uses its own setting. A box with current software always uses its own setting. |
| `confirm` | `true` shows a message that waits to be closed with the remote control, instead of a popup. A box with current software also closes it once the time set there for such messages is up. |

The standard action `notify.send_message` works too; it shows a popup, with
the title – if you give one – as first line. A box in standby shows nothing.

## Settings

Open **Settings → Devices & services → Neutrino** and select **Configure** on
a box.

| Setting | Default | Meaning |
| --- | --- | --- |
| Ask the box every | 10 s | How often Home Assistant asks the box what it is doing (5 s to 1 h). A command from Home Assistant shows its effect right away, without waiting for the next query. So does what you do at a box with current software: it tells Home Assistant by itself. |
| Bouquets in the source list | first favorites bouquet | The channels of these bouquets fill the source list of the media player. Without a selection the first favorites bouquet is used, or the first bouquet if the box has no favorites. |

The channel list is read when the box is added and then once an hour. A box
with current software also tells when its bouquets were edited, and the list
is read again at once. For a box with older software, reload the box in Home
Assistant (menu of the box → **Reload**) to re-read the list at once.

A box with current software that cannot be reached is looked for every 15
seconds, whatever you set here, so it is back in Home Assistant moments after
you switch it on. A box with older software is back with its next query.

Home Assistant can also stop asking a box by itself: open the menu of the
box, choose **System options** and switch off polling there. A box with
current software still shows what you do at it, because it tells Home
Assistant. A box with older software is then asked only after a command and
when an automation calls `homeassistant.update_entity`.

## Examples

### Tell the TV when the washing machine has finished

```yaml
alias: "Washing machine finished: tell the TV"
triggers:
  - trigger: state
    entity_id: binary_sensor.washing_machine
    from: "on"
    to: "off"
conditions:
  - condition: state
    entity_id: media_player.ax_hd60
    state: playing
actions:
  - action: neutrino.send_message
    target:
      entity_id: notify.ax_hd60
    data:
      message: "The washing machine has finished."
      timeout: 15
```

### Switch to the news at eight

```yaml
alias: "News at eight"
triggers:
  - trigger: time
    at: "19:59:30"
actions:
  - action: media_player.select_source
    target:
      entity_id: media_player.ax_hd60
    data:
      source: "Das Erste HD"
```

### All boxes to standby at night, unless one is recording

```yaml
alias: "Boxes off at night"
triggers:
  - trigger: time
    at: "01:00:00"
actions:
  - if:
      - condition: state
        entity_id: binary_sensor.living_room_recording
        state: "off"
    then:
      - action: media_player.turn_off
        target:
          entity_id: media_player.living_room
  - if:
      - condition: state
        entity_id: binary_sensor.bedroom_recording
        state: "off"
    then:
      - action: media_player.turn_off
        target:
          entity_id: media_player.bedroom
```

### Dashboard

The standard media control card shows channel, program, logo, volume and the
channel list:

```yaml
type: media-control
entity: media_player.ax_hd60
```

A button that presses a key:

```yaml
type: button
name: EPG
icon: mdi:television-guide
tap_action:
  action: perform-action
  perform_action: remote.send_command
  target:
    entity_id: remote.ax_hd60
  data:
    command: epg
```

## Troubleshooting

**“No answer from this address” when adding a box**

- *Likely cause:* the address is wrong, the box is switched off completely
  (standby is fine), or Home Assistant and the box are in separate networks.
- *Fix:* open `http://<address of the box>/` in a browser on the same
  network. If the web interface of the box does not appear there either, check
  the address on the box and switch the box on.
- *Verify:* `http://<address of the box>/control/info` shows one line with the
  name of the software.

**“Something answers at this address, but not like a Neutrino box”**

- *Likely cause:* the address belongs to another device, or the port is the
  wrong one.
- *Fix:* check the address and the port. The port is `80` unless you changed
  it on the box.

**The box asks for a login, and the login is refused**

- *Likely cause:* the box wants the user name and password of its own web
  interface. They are not the ones of Home Assistant.
- *Fix:* enter the user name and password you sign in with at the web
  interface of the box in a browser. The user name is `root` unless you
  changed it.

**“The box still has its first password”**

- *Likely cause:* a box with current software takes commands only once its
  first password – the one it came with or showed on the TV – is replaced.
- *Fix:* open `http://<address of the box>/` in a browser, sign in and set a
  password of your own, with at least 8 characters. Then enter that password
  in Home Assistant.

**“After several wrong sign-ins the box takes none for the moment”**

- *Likely cause:* after wrong passwords the box slows sign-ins down, for
  every device – your browser included.
- *Fix:* wait a minute, then enter the right password.

**“The box does not answer under this name”**

- *Likely cause:* a box with current software answers only under its IP
  address and under names it knows as its own.
- *Fix:* enter the IP address of the box.

**A box shows what it does, but takes no command (“only after signing in”)**

- *Likely cause:* the box got new software that asks for a login, and Home
  Assistant has none stored for it.
- *Fix:* the box shows a notice under **Settings → Devices & services**.
  Select it and enter the user name and password of the box's web interface.

**All entities of a box are “unavailable”**

- *Likely cause:* the box is switched off completely or has a new address.
- *Fix:* switch the box on. If its address changed, use **Reconfigure** (see
  [above](#changing-the-address-or-the-login-later)) and give the box a fixed
  address in your router.

**A message does not appear on the TV**

- *Likely cause:* the box is in standby. Neutrino shows messages only while it
  is awake.
- *Fix:* wake the box first, or send the message only while the media player
  is not `off` – as in the first example above.

**A channel is missing in the source list**

- *Likely cause:* the source list holds the channels of the selected bouquets
  only.
- *Fix:* select more bouquets under [Settings](#settings), or switch by name
  with `media_player.select_source` – that works for every channel the box
  knows.

**Turning the box on from Home Assistant does nothing**

- *Likely cause:* the box is switched off completely. Home Assistant can wake
  a box from standby, but cannot switch on a box that is off.

For anything else, download the diagnostics of the box (device page → menu →
**Download diagnostics**) and open an
[issue](https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration/issues).
Address, login and hardware address are removed from that file.

## How it works and what it cannot do

- Home Assistant talks to the web server that is built into Neutrino, over
  HTTP. A box with current software is asked over its `/api/v1` interface. A
  box with older software does not have that one and is asked over the
  `/control/` interface, which Tuxbox-Neutrino and compatible forks have had
  for many years. Home Assistant finds out by itself which of the two a box
  offers, and again after the box was away – so a box keeps working when it
  gets new software or starts another image.
- Boxes are added by address. Neutrino does not announce itself in the
  network, so Home Assistant cannot find boxes by itself.
- A box with current software tells Home Assistant at once when the channel,
  the volume, standby or a recording changes. In addition every box is asked
  every few seconds; that is how changes at a box with older software show
  up, by default within 10 seconds.
- Program times come from the program guide of the box. Without guide data
  for a channel, the program sensors are `unknown`.
- Timers, recordings and the movie archive of the box are not available in
  Home Assistant.

What differs between the two kinds of boxes:

| | Current software (`/api/v1`) | Older software (`/control/`) |
| --- | --- | --- |
| Login | User name and password of the web interface, always | Only if you protected the web server |
| What you do at the box | Shows at once | Shows with the next query |
| How long a message stays | Setting of the box | `timeout` of the action, or the setting of the box |

To see which kind a box is, open `http://<address of the box>/api/v1/session`
in a browser: a box with current software answers with a short text in curly
braces, a box with older software with an error page.

### How it was tested

An automated test suite runs the integration against an emulated box
(`tests/fake_box.py`) that speaks both HTTP interfaces, including the quirks
of older builds. Most tests run twice, once for each interface.

Reading – device data, state, program guide, bouquets, channels and logos –
was also checked against real boxes: over `/control/` with an older and a
current Tuxbox-Neutrino build, over `/api/v1` with two current builds, where
the event stream was opened as well. Adding boxes was done with real ones too:
for a box with current software the dialog asked for its login and Home
Assistant signed in over `/api/v1`; a box with older software was added
without one. What a box announces on its event stream, and commands that
change something on a box, were tested against the emulated box only.

The whole path – adding boxes, signing in, controlling them, settings and
diagnostics – was also run in a real Home Assistant 2026.2 instance against
two emulated boxes, one of each kind. The dialogs for adding a box, including
the sign-in, and for a new address were walked through in the browser in
English and in German. On GitHub the test suite runs against Home Assistant
2026.2 and the newest release, with every change and once a month.

Installing through the Marketplace was tried on Home Assistant 2026.11: added
by link, installed and loaded without a restart, then three real boxes set up
there – two over `/control/`, one over `/api/v1` with its login.

## Development

You need Python 3.13 or newer.

```sh
git clone https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration.git
cd neutrino-homeassistant-integration
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest tests
.venv/bin/ruff check .
```

The tests start a small web server that behaves like a box; no real box is
needed. To try the integration by hand without a box, start that server on its
own and add `127.0.0.1` with port `8080` in Home Assistant. Run one of the
two commands: the first is a box with older software, the second a box with
current software that asks for the login `root` / `example-password`.

```sh
.venv/bin/python -m tests.fake_box --port 8080
.venv/bin/python -m tests.fake_box --port 8080 --api-v1 \
    --username root --password example-password
```

| Path | Content |
| --- | --- |
| `custom_components/neutrino/api.py` | Client for a box, which picks the interface the box offers; free of Home Assistant code, like the next four |
| `custom_components/neutrino/coreapi.py` | The `/api/v1` interface: sign-in, reading, commands, event stream |
| `custom_components/neutrino/control.py` | The `/control/` interface of older software |
| `custom_components/neutrino/link.py`, `model.py` | The HTTP connection to a box, and what both interfaces tell about it |
| `custom_components/neutrino/coordinator.py` | Keeps the state of one box up to date and sends it commands |
| `custom_components/neutrino/config_flow.py` | Dialogs to add a box and to change its settings |
| `custom_components/neutrino/*.py` | One file per kind of entity |
| `custom_components/neutrino/translations/` | Texts, English and German |
| `tests/` | Test suite and the emulated box |
| `docs/images/` | The icon as a vector drawing, and the screenshots |

Releases come about by themselves: every push to `master` that changes
`custom_components/` or `hacs.json` is released once Tests and Validate passed
for it. The workflow sets the patch version to the number of commits since the
tag of the version line (`v0.1` for 0.1.x), the version commit included, tags
it and writes the release notes from the commit subjects. So do not change the
version in `manifest.json` by hand. A new line, for example 0.2, is started
with the workflow *Manifest Version Line*.

Bug reports and pull requests are welcome.

## License

[MIT](LICENSE)

The icon is the logo of the
[Tuxbox-Neutrino](https://github.com/tuxbox-neutrino) project.
