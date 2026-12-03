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
- **Messages on the TV**, as a popup or as a message that waits for OK.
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

The web server of the box is part of Neutrino and is on by default. If you
protected it with a login, have the user name and password ready.

## Install

### With HACS (recommended)

[HACS](https://www.hacs.xyz/) installs the integration and tells you about
updates.

1. Open HACS in Home Assistant.
2. Open the menu with the three dots at the top right and choose
   **Custom repositories**.
3. Enter `https://github.com/dbt1/neutrino-homeassistant-integration` as
   repository, choose **Integration** as type and select **Add**.
4. Search for **Neutrino** in HACS, open it and select **Download**.
5. Restart Home Assistant.

### By hand

1. Download this repository:
   [ZIP archive](https://github.com/dbt1/neutrino-homeassistant-integration/archive/refs/heads/master.zip).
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
wget -O neutrino.tar.gz https://github.com/dbt1/neutrino-homeassistant-integration/archive/refs/heads/master.tar.gz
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
4. If the box asks for a login, a second step asks for user name and password.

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
entities and history when its IP address changes.

Two boxes of the same model get the same name at first. Rename the devices –
for example *Living room* and *Bedroom* – so you can tell them apart.

### Changing the address or the login later

Open **Settings → Devices & services → Neutrino**, open the menu of the box
and choose **Reconfigure** to enter a new address. If the box starts to refuse
the stored login, Home Assistant asks for the new one by itself.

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
| `timeout` | Seconds until the message disappears. Without it the box uses its own setting. |
| `confirm` | `true` shows a message that stays until somebody presses OK, instead of a popup. |

The standard action `notify.send_message` works too; it shows a popup, with
the title – if you give one – as first line. A box in standby shows nothing.

## Settings

Open **Settings → Devices & services → Neutrino** and select **Configure** on
a box.

| Setting | Default | Meaning |
| --- | --- | --- |
| Ask the box every | 10 s | How often Home Assistant asks the box what it is doing (5 s to 1 h). A command from Home Assistant shows its effect right away, without waiting for the next query. |
| Bouquets in the source list | first favorites bouquet | The channels of these bouquets fill the source list of the media player. Without a selection the first favorites bouquet is used, or the first bouquet if the box has no favorites. |

The channel list is read when the box is added and then once an hour. To
re-read it at once after editing bouquets on the box, reload the box in Home
Assistant (menu of the box → **Reload**).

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

- *Likely cause:* the web server of the box has its own user name and
  password. They are not the ones of Home Assistant.
- *Fix:* enter the user name and password that the web interface of the box
  asks for in a browser.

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
[issue](https://github.com/dbt1/neutrino-homeassistant-integration/issues).
Address, login and hardware address are removed from that file.

## How it works and what it cannot do

- Home Assistant asks each box every few seconds over HTTP, using the
  `/control/` interface of Neutrino's built-in web server. That interface
  exists in Tuxbox-Neutrino and in compatible forks, so the integration does
  not depend on one particular build.
- Boxes are added by address. Neutrino does not announce itself in the
  network, so Home Assistant cannot find boxes by itself.
- Changes made on the box itself show up in Home Assistant with the next
  query, by default within 10 seconds.
- Program times come from the program guide of the box. Without guide data
  for a channel, the program sensors are `unknown`.
- Timers, recordings and the movie archive of the box are not available in
  Home Assistant.

### How it was tested

An automated test suite runs the integration against an emulated box
(`tests/fake_box.py`) that speaks the same HTTP interface, including the
quirks of older builds. Reading – device data, state, program guide,
bouquets, channels and logos – was also checked against real boxes with an
older and a current Tuxbox-Neutrino build. Commands that change something on a
box were tested against the emulated box only.

The whole path – adding two boxes in the user interface, controlling them,
settings and diagnostics – was also run in a real Home Assistant 2026.2
instance against two emulated boxes, in English and in German. On GitHub the
test suite runs against Home Assistant 2026.2 and the newest release, with
every change and once a month.

## Development

You need Python 3.13 or newer.

```sh
git clone https://github.com/dbt1/neutrino-homeassistant-integration.git
cd neutrino-homeassistant-integration
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest tests
.venv/bin/ruff check .
```

The tests start a small web server that behaves like a box; no real box is
needed. To try the integration by hand without a box, start that server on its
own and add `127.0.0.1` with port `8080` in Home Assistant:

```sh
.venv/bin/python -m tests.fake_box --port 8080
```

| Path | Content |
| --- | --- |
| `custom_components/neutrino/api.py` | Client for the HTTP interface of the box, free of Home Assistant code |
| `custom_components/neutrino/coordinator.py` | Polls one box and sends it commands |
| `custom_components/neutrino/config_flow.py` | Dialogs to add a box and to change its settings |
| `custom_components/neutrino/*.py` | One file per kind of entity |
| `custom_components/neutrino/translations/` | Texts, English and German |
| `tests/` | Test suite and the emulated box |
| `docs/images/` | The icon as a vector drawing, and the screenshots |

Bug reports and pull requests are welcome.

## License

[MIT](LICENSE)
