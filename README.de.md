# Neutrino für Home Assistant

<img src="custom_components/neutrino/brand/icon.png" alt="" width="96" align="right">

[English version](README.md)

Bindet Set-Top-Boxen mit [Neutrino](https://github.com/tuxbox-neutrino) in
[Home Assistant](https://www.home-assistant.io/) ein: sehen, was läuft, Sender
umschalten, Lautstärke regeln, die Box in den Standby schicken, jede Taste der
Fernbedienung drücken und Meldungen auf dem Fernseher anzeigen – aus
Dashboards, Automationen und Skripten.

Du kannst **beliebig viele Boxen** hinzufügen. Jede wird ein eigenes Gerät mit
eigenen Entitäten.

Alles läuft in deinem Heimnetz. Home Assistant spricht direkt mit dem
Webserver, der in Neutrino eingebaut ist; auf der Box muss nichts installiert
werden, und es ist keine Cloud beteiligt.

## Inhalt

- [Was du bekommst](#was-du-bekommst)
- [Was du brauchst](#was-du-brauchst)
- [Installieren](#installieren)
- [Eine Box hinzufügen](#eine-box-hinzufügen)
- [Entitäten](#entitäten)
- [Aktionen](#aktionen)
- [Einstellungen](#einstellungen)
- [Beispiele](#beispiele)
- [Fehlersuche](#fehlersuche)
- [Wie es arbeitet und was es nicht kann](#wie-es-arbeitet-und-was-es-nicht-kann)
- [Entwicklung](#entwicklung)
- [Lizenz](#lizenz)

## Was du bekommst

- Einen **Media-Player** je Box: an/Standby, Lautstärke, Stummschaltung, der
  laufende Sender mit Logo, die laufende Sendung mit Fortschritt, eine
  Senderliste zur Auswahl, nächster/vorheriger Sender und ein Medien-Browser
  mit allen TV- und Radio-Bouquets (den Senderlisten der Box).
- Eine **Fernbedienung**, die jede Taste auf der Box drückt.
- **Meldungen auf dem Fernseher**, als Popup oder als Meldung, die auf OK
  wartet.
- **Sensoren** für den Sender, die laufende und die nächste Sendung und – wenn
  du sie möchtest – Signalwerte des Tuners.
- Eine **Aufnahme-Anzeige**, zum Beispiel damit Automationen die Box nicht
  ausschalten, während sie aufnimmt.
- **Tasten**, um die Box neu zu starten oder auszuschalten.

## Was du brauchst

- Home Assistant 2026.2 oder neuer.
- Eine Box mit Tuxbox-Neutrino oder einem kompatiblen Fork, eingeschaltet oder
  im Standby, die Home Assistant über dein Netz erreicht.
- Die Adresse der Box (IP-Adresse oder Hostname). Die Box zeigt sie unter
  *Einstellungen → Netzwerk*; dein Router führt sie ebenfalls auf. Gib der Box
  im Router eine feste Adresse, sonst verliert Home Assistant sie, wenn die
  Adresse wechselt.

Der Webserver der Box gehört zu Neutrino und ist von Haus aus an. Hast du ihn
mit einer Anmeldung geschützt, halte Benutzername und Passwort bereit.

## Installieren

### Mit HACS (empfohlen)

[HACS](https://www.hacs.xyz/) installiert die Integration und meldet
Aktualisierungen.

1. Öffne HACS in Home Assistant.
2. Öffne oben rechts das Menü mit den drei Punkten und wähle
   **Benutzerdefinierte Repositories**.
3. Trage `https://github.com/dbt1/neutrino-homeassistant-integration` als
   Repository ein, wähle als Typ **Integration** und dann **Hinzufügen**.
4. Suche in HACS nach **Neutrino**, öffne den Eintrag und wähle
   **Herunterladen**.
5. Starte Home Assistant neu.

### Von Hand

1. Lade dieses Repository herunter:
   [ZIP-Archiv](https://github.com/dbt1/neutrino-homeassistant-integration/archive/refs/heads/master.zip).
2. Kopiere den Ordner `custom_components/neutrino` aus dem Archiv in den
   Ordner `custom_components` deiner Home-Assistant-Konfiguration (der Ordner,
   in dem `configuration.yaml` liegt). Lege `custom_components` an, falls es
   ihn noch nicht gibt. Das Ergebnis ist
   `custom_components/neutrino/manifest.json`.
3. Starte Home Assistant neu.

Mit einem Terminal auf dem Home-Assistant-Rechner erledigen diese Befehle die
Schritte 1 und 2. Sie legen `custom_components/neutrino` im aktuellen Ordner an
und ersetzen eine ältere Kopie. Führe sie in dem Ordner aus, in dem
`configuration.yaml` liegt:

```sh
mkdir -p custom_components
wget -O neutrino.tar.gz https://github.com/dbt1/neutrino-homeassistant-integration/archive/refs/heads/master.tar.gz
tar -xzf neutrino.tar.gz --strip-components=2 -C custom_components \
    neutrino-homeassistant-integration-master/custom_components/neutrino
rm neutrino.tar.gz
```

## Eine Box hinzufügen

1. Öffne in Home Assistant **Einstellungen → Geräte & Dienste** und wähle
   **Integration hinzufügen**.
2. Suche nach **Neutrino** und wähle den Eintrag.
3. Trage die Adresse der Box ein – ihre IP-Adresse, ihren Hostnamen oder den
   Link, mit dem du ihre Weboberfläche öffnest. Lass den Port auf `80`, sofern
   du den Port des Webservers der Box nicht geändert hast.
4. Verlangt die Box eine Anmeldung, fragt ein zweiter Schritt nach
   Benutzername und Passwort.

<img src="docs/images/add-box-de.png" width="480" alt="Der Dialog „Neutrino-Box hinzufügen“ mit je einem Feld für Adresse und Port">

Home Assistant zeigt die Box danach als neues Gerät, benannt nach Hersteller
und Modell, zum Beispiel *AX HD60*. Du kannst ihr gleich einen anderen Namen
und einen Bereich geben.

**Prüfe, ob es geklappt hat:** Öffne das Gerät. Der Media-Player zeigt den
Sender, auf dem die Box steht. Ändere die Lautstärke in Home Assistant: Die
Box wird lauter oder leiser.

<img src="docs/images/device-de.png" width="320" alt="Geräteseite einer Box: Media-Player mit Lautstärke, Fernbedienung und Sensoren für Sender, Sendung und Aufnahme">

### Weitere Boxen

Wiederhole die Schritte oben für jede Box. Jede Box wird an ihrer
Hardware-Adresse im Netz erkannt. Deshalb lässt sich dieselbe Box nicht doppelt
hinzufügen, und eine Box behält ihre Entitäten und ihren Verlauf, wenn sich
ihre IP-Adresse ändert.

Zwei Boxen desselben Modells heißen zunächst gleich. Benenne die Geräte um –
zum Beispiel in *Wohnzimmer* und *Schlafzimmer* –, damit du sie
auseinanderhalten kannst.

### Adresse oder Anmeldung später ändern

Öffne **Einstellungen → Geräte & Dienste → Neutrino**, öffne das Menü der Box
und wähle **Neu konfigurieren**, um eine neue Adresse einzutragen. Lehnt die
Box die gespeicherte Anmeldung irgendwann ab, fragt Home Assistant von selbst
nach der neuen.

## Entitäten

Die Beispiele gehen von einer Box namens *AX HD60* aus. Die Entitäts-IDs
richten sich nach dem Gerätenamen und nach der Sprache, auf die Home Assistant
eingestellt ist. Hier stehen die IDs einer deutschen Installation; mit
englischer Oberfläche heißen sie zum Beispiel `sensor.ax_hd60_channel`. Die
tatsächlichen IDs findest du auf der Geräteseite.

| Entität | Beispiel-ID | Was sie tut |
| --- | --- | --- |
| Media-Player | `media_player.ax_hd60` | Zustand `playing`, solange die Box TV oder Radio zeigt, `on` in anderen Betriebsarten, `off` im Standby. Lautstärke, Stummschaltung, Sender als Quelle, Titel und Fortschritt der Sendung, Senderlogo, nächster/vorheriger Sender, Medien-Browser. |
| Fernbedienung | `remote.ax_hd60` | Drückt Tasten. An/aus steht für wach/Standby. |
| Benachrichtigung | `notify.ax_hd60` | Zeigt eine Meldung auf dem Fernseher. |
| Sender | `sensor.ax_hd60_sender` | Name des laufenden Senders. |
| Sendung | `sensor.ax_hd60_sendung` | Titel der laufenden Sendung. Attribute: `subtitle`, `description`, `start`, `end`. |
| Nächste Sendung | `sensor.ax_hd60_nachste_sendung` | Titel der folgenden Sendung. Attribute: `subtitle`, `description`, `start`, `end`. |
| Aufnahme | `binary_sensor.ax_hd60_aufnahme` | An, solange die Box aufnimmt, auch im Standby. |
| Neu starten | `button.ax_hd60_neu_starten` | Startet die Box neu. |
| Ausschalten | `button.ax_hd60_ausschalten` | Schaltet die Box ganz aus. Home Assistant kann sie danach nicht wieder einschalten. |
| Signalstärke, Signal-Rausch-Abstand, Bitfehlerrate | `sensor.ax_hd60_signalstarke` … | Werte des Tuners. Zunächst abgeschaltet; aktiviere sie auf der Geräteseite, wenn du sie möchtest. |

Im Standby sind die Sensoren für Sender und Sendung `unknown`. Ist die Box
ausgeschaltet oder nicht erreichbar, sind alle Entitäten `unavailable`.

## Aktionen

Neben den üblichen Media-Player-Aktionen (`media_player.turn_on`, `turn_off`,
`volume_set`, `volume_mute`, `media_next_track`, …) brauchst du vor allem
diese.

### Auf einen Sender schalten

```yaml
action: media_player.select_source
target:
  entity_id: media_player.ax_hd60
data:
  source: "ZDF HD"
```

Hier geht jeder Sendername, den die Box kennt, nicht nur die Namen aus der
Quellenliste. Eine Box im Standby wird vorher aufgeweckt.

`media_player.play_media` tut dasselbe und nimmt zusätzlich die Sender-ID der
Box:

```yaml
action: media_player.play_media
target:
  entity_id: media_player.ax_hd60
data:
  media_content_type: channel
  media_content_id: "ZDF HD"
```

### Tasten der Fernbedienung drücken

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

Tasten schreibst du so, wie die Box sie nennt, mit oder ohne das führende
`KEY_`, groß oder klein: `ok`, `KEY_OK`, `volume up` und `KEY_VOLUMEUP` gehen
alle. Gängige Tasten:

| Gruppe | Tasten |
| --- | --- |
| Navigation | `up`, `down`, `left`, `right`, `ok`, `home` (die EXIT-Taste), `menu`, `info`, `help` |
| Ziffern | `0` … `9` |
| Farben | `red`, `green`, `yellow`, `blue` |
| Sender und Seiten | `pageup`, `pagedown`, `tv`, `radio`, `favorites`, `sat`, `epg`, `text` |
| Ton | `volumeup`, `volumedown`, `mute`, `audio` |
| Wiedergabe und Aufnahme | `play`, `pause`, `playpause`, `stop`, `rewind`, `forward`, `record`, `next`, `previous` |
| Ein/Aus | `power` |

Welche Tasten es gibt, hängt vom Neutrino-Stand der Box ab. Nimmt die Box eine
Taste nicht an, schlägt die Aktion mit einer Meldung fehl, die die Taste nennt.

### Eine Meldung auf dem Fernseher anzeigen

```yaml
action: neutrino.send_message
target:
  entity_id: notify.ax_hd60
data:
  message: "Die Waschmaschine ist fertig."
  timeout: 15
```

| Feld | Bedeutung |
| --- | --- |
| `message` | Der Text. Pflicht. |
| `timeout` | Sekunden, bis die Meldung verschwindet. Ohne Angabe gilt die Einstellung der Box. |
| `confirm` | `true` zeigt eine Meldung, die stehen bleibt, bis jemand OK drückt, statt eines Popups. |

Die Standard-Aktion `notify.send_message` geht ebenfalls; sie zeigt ein Popup,
mit dem Titel – falls angegeben – als erster Zeile. Eine Box im Standby zeigt
nichts an.

## Einstellungen

Öffne **Einstellungen → Geräte & Dienste → Neutrino** und wähle bei einer Box
**Konfigurieren**.

| Einstellung | Vorgabe | Bedeutung |
| --- | --- | --- |
| Box abfragen alle | 10 s | Wie oft Home Assistant die Box fragt, was sie gerade tut (5 s bis 1 h). Ein Befehl aus Home Assistant zeigt seine Wirkung sofort, ohne auf die nächste Abfrage zu warten. |
| Bouquets in der Quellenliste | erstes Favoriten-Bouquet | Die Sender dieser Bouquets füllen die Quellenliste des Media-Players. Ohne Auswahl gilt das erste Favoriten-Bouquet oder, wenn die Box keine Favoriten hat, das erste Bouquet. |

Die Senderliste wird beim Hinzufügen der Box gelesen und danach einmal pro
Stunde. Um sie nach dem Bearbeiten der Bouquets auf der Box sofort neu zu
lesen, lade die Box in Home Assistant neu (Menü der Box → **Neu laden**).

## Beispiele

### Dem Fernseher sagen, dass die Waschmaschine fertig ist

```yaml
alias: "Waschmaschine fertig: Meldung auf dem TV"
triggers:
  - trigger: state
    entity_id: binary_sensor.waschmaschine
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
      message: "Die Waschmaschine ist fertig."
      timeout: 15
```

### Um acht auf die Nachrichten schalten

```yaml
alias: "Nachrichten um acht"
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

### Nachts alle Boxen in den Standby, außer eine nimmt auf

```yaml
alias: "Boxen nachts aus"
triggers:
  - trigger: time
    at: "01:00:00"
actions:
  - if:
      - condition: state
        entity_id: binary_sensor.wohnzimmer_aufnahme
        state: "off"
    then:
      - action: media_player.turn_off
        target:
          entity_id: media_player.wohnzimmer
  - if:
      - condition: state
        entity_id: binary_sensor.schlafzimmer_aufnahme
        state: "off"
    then:
      - action: media_player.turn_off
        target:
          entity_id: media_player.schlafzimmer
```

### Dashboard

Die normale Mediensteuerungs-Karte zeigt Sender, Sendung, Logo, Lautstärke und
die Senderliste:

```yaml
type: media-control
entity: media_player.ax_hd60
```

Eine Schaltfläche, die eine Taste drückt:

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

## Fehlersuche

**„Unter dieser Adresse antwortet nichts“ beim Hinzufügen einer Box**

- *Wahrscheinliche Ursache:* Die Adresse stimmt nicht, die Box ist ganz
  ausgeschaltet (Standby ist in Ordnung), oder Home Assistant und die Box
  hängen in getrennten Netzen.
- *Abhilfe:* Öffne `http://<Adresse der Box>/` in einem Browser im selben
  Netz. Erscheint die Weboberfläche der Box dort auch nicht, prüfe die Adresse
  an der Box und schalte die Box ein.
- *Kontrolle:* `http://<Adresse der Box>/control/info` zeigt eine Zeile mit
  dem Namen der Software.

**„Unter dieser Adresse antwortet etwas, aber nicht wie eine Neutrino-Box“**

- *Wahrscheinliche Ursache:* Die Adresse gehört einem anderen Gerät, oder der
  Port ist der falsche.
- *Abhilfe:* Prüfe Adresse und Port. Der Port ist `80`, sofern du ihn an der
  Box nicht geändert hast.

**Die Box verlangt eine Anmeldung, und die Anmeldung wird abgelehnt**

- *Wahrscheinliche Ursache:* Der Webserver der Box hat einen eigenen
  Benutzernamen und ein eigenes Passwort. Es sind nicht die von Home
  Assistant.
- *Abhilfe:* Trage den Benutzernamen und das Passwort ein, nach denen die
  Weboberfläche der Box im Browser fragt.

**Alle Entitäten einer Box sind „nicht verfügbar“**

- *Wahrscheinliche Ursache:* Die Box ist ganz ausgeschaltet oder hat eine neue
  Adresse.
- *Abhilfe:* Schalte die Box ein. Hat sich ihre Adresse geändert, nutze **Neu
  konfigurieren** (siehe
  [oben](#adresse-oder-anmeldung-später-ändern)) und gib der Box im Router
  eine feste Adresse.

**Eine Meldung erscheint nicht auf dem Fernseher**

- *Wahrscheinliche Ursache:* Die Box ist im Standby. Neutrino zeigt Meldungen
  nur an, solange es wach ist.
- *Abhilfe:* Wecke die Box vorher auf, oder sende die Meldung nur, solange der
  Media-Player nicht `off` ist – wie im ersten Beispiel oben.

**Ein Sender fehlt in der Quellenliste**

- *Wahrscheinliche Ursache:* Die Quellenliste enthält nur die Sender der
  ausgewählten Bouquets.
- *Abhilfe:* Wähle unter [Einstellungen](#einstellungen) weitere Bouquets,
  oder schalte per Name mit `media_player.select_source` um – das geht mit
  jedem Sender, den die Box kennt.

**Einschalten aus Home Assistant bewirkt nichts**

- *Wahrscheinliche Ursache:* Die Box ist ganz ausgeschaltet. Home Assistant
  kann eine Box aus dem Standby wecken, aber keine ausgeschaltete Box
  einschalten.

Für alles andere: Lade die Diagnose der Box herunter (Geräteseite → Menü →
**Diagnosedaten herunterladen**) und eröffne ein
[Issue](https://github.com/dbt1/neutrino-homeassistant-integration/issues).
Adresse, Anmeldung und Hardware-Adresse werden aus dieser Datei entfernt.

## Wie es arbeitet und was es nicht kann

- Home Assistant fragt jede Box alle paar Sekunden per HTTP ab, über die
  `/control/`-Schnittstelle des in Neutrino eingebauten Webservers. Diese
  Schnittstelle gibt es in Tuxbox-Neutrino und in kompatiblen Forks; die
  Integration hängt also nicht an einem bestimmten Stand.
- Boxen werden über ihre Adresse hinzugefügt. Neutrino meldet sich nicht von
  selbst im Netz, deshalb kann Home Assistant Boxen nicht selbst finden.
- Änderungen direkt an der Box erscheinen in Home Assistant mit der nächsten
  Abfrage, in der Voreinstellung innerhalb von 10 Sekunden.
- Die Sendezeiten stammen aus dem Programmführer der Box. Fehlen einem Sender
  die Programmdaten, sind die Sendungs-Sensoren `unknown`.
- Timer, Aufnahmen und das Filmarchiv der Box stehen in Home Assistant nicht
  zur Verfügung.

### Wie getestet wurde

Eine automatische Testsuite lässt die Integration gegen eine nachgebildete Box
laufen (`tests/fake_box.py`), die dieselbe HTTP-Schnittstelle spricht,
einschließlich der Eigenheiten älterer Stände. Das Lesen – Gerätedaten,
Zustand, Programmführer, Bouquets, Sender und Logos – wurde zusätzlich an
echten Boxen mit einem älteren und einem aktuellen Tuxbox-Neutrino geprüft.
Befehle, die an einer Box etwas ändern, wurden nur gegen die nachgebildete Box
getestet.

Der ganze Weg – zwei Boxen in der Oberfläche hinzufügen, steuern,
Einstellungen und Diagnose – lief außerdem in einer echten Instanz von Home
Assistant 2026.2 gegen zwei nachgebildete Boxen, auf Englisch und auf Deutsch.
Auf GitHub läuft die Testsuite gegen Home Assistant 2026.2 und den neuesten
Stand, bei jeder Änderung und einmal im Monat.

## Entwicklung

Du brauchst Python 3.13 oder neuer.

```sh
git clone https://github.com/dbt1/neutrino-homeassistant-integration.git
cd neutrino-homeassistant-integration
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest tests
.venv/bin/ruff check .
```

Die Tests starten einen kleinen Webserver, der sich wie eine Box verhält; eine
echte Box ist nicht nötig. Um die Integration ohne Box von Hand auszuprobieren,
starte diesen Server einzeln und füge in Home Assistant `127.0.0.1` mit Port
`8080` hinzu:

```sh
.venv/bin/python -m tests.fake_box --port 8080
```

| Pfad | Inhalt |
| --- | --- |
| `custom_components/neutrino/api.py` | Client für die HTTP-Schnittstelle der Box, frei von Home-Assistant-Code |
| `custom_components/neutrino/coordinator.py` | Fragt eine Box ab und sendet ihr Befehle |
| `custom_components/neutrino/config_flow.py` | Dialoge zum Hinzufügen einer Box und für ihre Einstellungen |
| `custom_components/neutrino/*.py` | Je Entitätsart eine Datei |
| `custom_components/neutrino/translations/` | Texte, englisch und deutsch |
| `tests/` | Testsuite und die nachgebildete Box |
| `docs/images/` | Das Icon als Vektorzeichnung und die Bildschirmfotos |

Fehlerberichte und Pull Requests sind willkommen.

## Lizenz

[MIT](LICENSE)
