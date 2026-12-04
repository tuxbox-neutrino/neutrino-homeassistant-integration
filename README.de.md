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
- **Meldungen auf dem Fernseher**, als Popup oder als Meldung, die darauf
  wartet, geschlossen zu werden.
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

Der Webserver der Box gehört zu Neutrino und ist von Haus aus an. Ob du eine
Anmeldung brauchst, hängt von der Software der Box ab:

- Eine Box mit **aktueller Software** nimmt Befehle erst nach einer Anmeldung
  an. Halte den Benutzernamen (`root`, sofern du ihn nicht geändert hast) und
  das Passwort ihrer Weboberfläche bereit. Hat die Box noch ihr erstes
  Passwort – das aus dem Auslieferungszustand oder das am Fernseher
  angezeigte –, braucht sie zuerst ein eigenes: Öffne die Weboberfläche der
  Box im Browser, melde dich an und vergib eines.
- Eine Box mit **älterer Software** verlangt nur dann eine Anmeldung, wenn du
  ihren Webserver damit geschützt hast.

Du musst nicht wissen, welche von beiden du hast: Der Dialog fragt nach der
Anmeldung, wenn die Box eine verlangt.

## Installieren

### Mit dem Marketplace (Home Assistant 2026.11 oder neuer, empfohlen)

Seit 2026.11 bringt Home Assistant seinen Community-Store fest eingebaut mit,
den Marketplace. Er installiert die Integration und meldet Aktualisierungen.

1. Öffne **Einstellungen → Marketplace**.
2. Wähle oben rechts **Über Link hinzufügen**.
3. Trage
   `https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration`
   als Link ein und füge das Repository hinzu. Dafür braucht der Marketplace
   eine Verbindung zu GitHub. Hat er noch keine, führt er dich durch die
   Anmeldung: Öffne den angezeigten Link, gib dort den Code ein und bestätige.
   Die Verbindung liest nur öffentliche Daten.
4. Öffne **Neutrino** in der Liste, wähle **Installieren** und bestätige mit
   **Installieren**.

Home Assistant lädt die Integration ohne Neustart und öffnet gleich den Dialog
für deine erste Box: weiter mit Schritt 3 unter
[Eine Box hinzufügen](#eine-box-hinzufügen). Nach einem Update der Integration
starte Home Assistant neu; eine Reparaturmeldung erinnert dich daran.

### Mit HACS (Home Assistant 2026.2 bis 2026.10)

[HACS](https://www.hacs.xyz/) installiert die Integration und meldet
Aktualisierungen. Aktualisierst du Home Assistant auf 2026.11 oder neuer,
übernimmt der Marketplace die Integration samt Updates von HACS.

1. Öffne HACS in Home Assistant.
2. Öffne oben rechts das Menü mit den drei Punkten und wähle
   **Benutzerdefinierte Repositories**.
3. Trage
   `https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration`
   als Repository ein, wähle als Typ **Integration** und dann **Hinzufügen**.
4. Suche in HACS nach **Neutrino**, öffne den Eintrag und wähle
   **Herunterladen**.
5. Starte Home Assistant neu.

### Von Hand

1. Lade dieses Repository herunter:
   [ZIP-Archiv](https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration/archive/refs/heads/master.zip).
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
wget -O neutrino.tar.gz https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration/archive/refs/heads/master.tar.gz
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
4. Verlangt die Box eine Anmeldung – eine Box mit aktueller Software tut das
   immer –, fragt ein zweiter Schritt nach Benutzername und Passwort ihrer
   Weboberfläche.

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
ihre IP-Adresse ändert. Eine Box mit aktueller Software wird auch dann
wiedererkannt, wenn sie vom Netzwerkkabel auf ihre WLAN-Karte wechselt.

Zwei Boxen desselben Modells heißen zunächst gleich. Benenne die Geräte um –
zum Beispiel in *Wohnzimmer* und *Schlafzimmer* –, damit du sie
auseinanderhalten kannst.

### Adresse oder Anmeldung später ändern

Öffne **Einstellungen → Geräte & Dienste → Neutrino**, öffne das Menü der Box
und wähle **Neu konfigurieren**, um eine neue Adresse einzutragen. Home
Assistant prüft, ob dort dieselbe Box antwortet, bevor es die gespeicherte
Anmeldung verwendet. Wo es das nicht prüfen kann – die Box verrät ohne
Anmeldung nichts oder nennt nichts, woran sie zu erkennen wäre –, fragt der
Dialog stattdessen nach Benutzername und Passwort.

Lehnt die Box die gespeicherte Anmeldung irgendwann ab – weil du ihr Passwort
geändert hast oder weil neue Software auf der Box eine Anmeldung verlangt, wo
die alte keine wollte –, fragt Home Assistant von selbst danach: Die Box zeigt
unter **Einstellungen → Geräte & Dienste** einen Hinweis, und der Dialog
dahinter nimmt Benutzername und Passwort entgegen.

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
| `timeout` | Sekunden, bis die Meldung verschwindet. Ohne Angabe gilt die Einstellung der Box. Bei einer Box mit aktueller Software gilt sie immer. |
| `confirm` | `true` zeigt statt eines Popups eine Meldung, die darauf wartet, mit der Fernbedienung geschlossen zu werden. Eine Box mit aktueller Software schließt sie außerdem, sobald die dort für solche Meldungen eingestellte Zeit abgelaufen ist. |

Die Standard-Aktion `notify.send_message` geht ebenfalls; sie zeigt ein Popup,
mit dem Titel – falls angegeben – als erster Zeile. Eine Box im Standby zeigt
nichts an.

## Einstellungen

Öffne **Einstellungen → Geräte & Dienste → Neutrino** und wähle bei einer Box
**Konfigurieren**.

| Einstellung | Vorgabe | Bedeutung |
| --- | --- | --- |
| Box abfragen alle | 10 s | Wie oft Home Assistant die Box fragt, was sie gerade tut (5 s bis 1 h). Ein Befehl aus Home Assistant zeigt seine Wirkung sofort, ohne auf die nächste Abfrage zu warten. Dasselbe gilt für das, was du an einer Box mit aktueller Software tust: Sie meldet es Home Assistant von selbst. |
| Bouquets in der Quellenliste | erstes Favoriten-Bouquet | Die Sender dieser Bouquets füllen die Quellenliste des Media-Players. Ohne Auswahl gilt das erste Favoriten-Bouquet oder, wenn die Box keine Favoriten hat, das erste Bouquet. |

Die Senderliste wird beim Hinzufügen der Box gelesen und danach einmal pro
Stunde. Eine Box mit aktueller Software meldet außerdem, wenn ihre Bouquets
bearbeitet wurden, und die Liste wird sofort neu gelesen. Bei einer Box mit
älterer Software lade die Box in Home Assistant neu (Menü der Box →
**Neu laden**), um die Liste sofort neu zu lesen.

Nach einer Box mit aktueller Software, die nicht erreichbar ist, sieht Home
Assistant alle 15 Sekunden – unabhängig von dieser Einstellung. So ist sie
kurz nach dem Einschalten wieder da. Eine Box mit älterer Software ist mit
ihrer nächsten Abfrage wieder da.

Home Assistant kann das Abfragen einer Box auch ganz lassen: Öffne das Menü
der Box, wähle **Systemoptionen** und schalte dort das Abfragen ab. Eine Box
mit aktueller Software zeigt weiterhin, was du an ihr tust, weil sie es Home
Assistant meldet. Eine Box mit älterer Software wird dann nur noch nach einem
Befehl gefragt und wenn eine Automation `homeassistant.update_entity`
aufruft.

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

- *Wahrscheinliche Ursache:* Die Box will Benutzername und Passwort ihrer
  eigenen Weboberfläche. Es sind nicht die von Home Assistant.
- *Abhilfe:* Trage den Benutzernamen und das Passwort ein, mit denen du dich
  im Browser an der Weboberfläche der Box anmeldest. Der Benutzername ist
  `root`, sofern du ihn nicht geändert hast.

**„Die Box hat noch ihr erstes Passwort“**

- *Wahrscheinliche Ursache:* Eine Box mit aktueller Software nimmt Befehle
  erst an, wenn ihr erstes Passwort – das aus dem Auslieferungszustand oder
  das am Fernseher angezeigte – ersetzt ist.
- *Abhilfe:* Öffne `http://<Adresse der Box>/` im Browser, melde dich an und
  vergib ein eigenes Passwort mit mindestens 8 Zeichen. Trage dieses Passwort
  dann in Home Assistant ein.

**„Nach mehreren falschen Anmeldungen nimmt die Box gerade keine an“**

- *Wahrscheinliche Ursache:* Nach falschen Passwörtern bremst die Box
  Anmeldungen aus, und zwar für jedes Gerät – auch für deinen Browser.
- *Abhilfe:* Warte eine Minute und trage dann das richtige Passwort ein.

**„Unter diesem Namen antwortet die Box nicht“**

- *Wahrscheinliche Ursache:* Eine Box mit aktueller Software antwortet nur
  unter ihrer IP-Adresse und unter Namen, die sie als ihre eigenen kennt.
- *Abhilfe:* Trage die IP-Adresse der Box ein.

**Eine Box zeigt, was sie tut, nimmt aber keinen Befehl an („erst nach einer
Anmeldung“)**

- *Wahrscheinliche Ursache:* Die Box hat neue Software bekommen, die eine
  Anmeldung verlangt, und Home Assistant hat keine für sie gespeichert.
- *Abhilfe:* Die Box zeigt unter **Einstellungen → Geräte & Dienste** einen
  Hinweis. Wähle ihn aus und trage Benutzername und Passwort der Weboberfläche
  der Box ein.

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
[Issue](https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration/issues).
Adresse, Anmeldung und Hardware-Adresse werden aus dieser Datei entfernt.

## Wie es arbeitet und was es nicht kann

- Home Assistant spricht per HTTP mit dem Webserver, der in Neutrino
  eingebaut ist. Eine Box mit aktueller Software wird über ihre
  `/api/v1`-Schnittstelle gefragt. Eine Box mit älterer Software hat diese
  nicht und wird über die `/control/`-Schnittstelle gefragt, die es in
  Tuxbox-Neutrino und in kompatiblen Forks seit vielen Jahren gibt. Home
  Assistant findet selbst heraus, welche von beiden eine Box anbietet, und
  erneut, nachdem die Box weg war – eine Box arbeitet also weiter, wenn sie
  neue Software bekommt oder ein anderes Image startet.
- Boxen werden über ihre Adresse hinzugefügt. Neutrino meldet sich nicht von
  selbst im Netz, deshalb kann Home Assistant Boxen nicht selbst finden.
- Eine Box mit aktueller Software meldet Home Assistant sofort, wenn sich
  Sender, Lautstärke, Standby oder eine Aufnahme ändern. Zusätzlich wird jede
  Box alle paar Sekunden gefragt; so erscheinen Änderungen an einer Box mit
  älterer Software, in der Voreinstellung innerhalb von 10 Sekunden.
- Die Sendezeiten stammen aus dem Programmführer der Box. Fehlen einem Sender
  die Programmdaten, sind die Sendungs-Sensoren `unknown`.
- Timer, Aufnahmen und das Filmarchiv der Box stehen in Home Assistant nicht
  zur Verfügung.

Worin sich die beiden Arten von Boxen unterscheiden:

| | Aktuelle Software (`/api/v1`) | Ältere Software (`/control/`) |
| --- | --- | --- |
| Anmeldung | Benutzername und Passwort der Weboberfläche, immer | Nur wenn du den Webserver geschützt hast |
| Was du an der Box tust | Erscheint sofort | Erscheint mit der nächsten Abfrage |
| Wie lange eine Meldung bleibt | Einstellung der Box | `timeout` der Aktion, sonst die Einstellung der Box |

Um zu sehen, zu welcher Art eine Box gehört, öffne
`http://<Adresse der Box>/api/v1/session` im Browser: Eine Box mit aktueller
Software antwortet mit einem kurzen Text in geschweiften Klammern, eine Box
mit älterer Software mit einer Fehlerseite.

### Wie getestet wurde

Eine automatische Testsuite lässt die Integration gegen eine nachgebildete Box
laufen (`tests/fake_box.py`), die beide HTTP-Schnittstellen spricht,
einschließlich der Eigenheiten älterer Stände. Die meisten Tests laufen
zweimal, einmal je Schnittstelle.

Das Lesen – Gerätedaten, Zustand, Programmführer, Bouquets, Sender und Logos –
wurde zusätzlich an echten Boxen geprüft: über `/control/` mit einem älteren
und einem aktuellen Tuxbox-Neutrino, über `/api/v1` mit zwei aktuellen
Ständen, wobei auch der Ereignisstrom geöffnet wurde. Auch das Hinzufügen lief
mit echten Boxen: Für eine Box mit aktueller Software fragte der Dialog nach
ihrer Anmeldung, und Home Assistant meldete sich über `/api/v1` an; eine Box
mit älterer Software wurde ohne Anmeldung hinzugefügt. Was eine Box auf ihrem
Ereignisstrom meldet, und Befehle, die an einer Box etwas ändern, wurden nur
gegen die nachgebildete Box getestet.

Der ganze Weg – Boxen hinzufügen, anmelden, steuern, Einstellungen und
Diagnose – lief außerdem in einer echten Instanz von Home Assistant 2026.2
gegen zwei nachgebildete Boxen, je eine von jeder Art. Die Dialoge zum
Hinzufügen einer Box samt Anmeldung und für eine neue Adresse wurden im
Browser auf Englisch und auf Deutsch durchgegangen. Auf GitHub läuft die
Testsuite gegen Home Assistant 2026.2 und den neuesten Stand, bei jeder
Änderung und einmal im Monat.

Die Installation über den Marketplace wurde mit Home Assistant 2026.11
ausprobiert: über den Link hinzugefügt, installiert und ohne Neustart geladen,
danach drei echte Boxen eingerichtet – zwei über `/control/`, eine über
`/api/v1` mit ihrer Anmeldung.

## Entwicklung

Du brauchst Python 3.13 oder neuer.

```sh
git clone https://github.com/tuxbox-neutrino/neutrino-homeassistant-integration.git
cd neutrino-homeassistant-integration
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest tests
.venv/bin/ruff check .
```

Die Tests starten einen kleinen Webserver, der sich wie eine Box verhält; eine
echte Box ist nicht nötig. Um die Integration ohne Box von Hand auszuprobieren,
starte diesen Server einzeln und füge in Home Assistant `127.0.0.1` mit Port
`8080` hinzu. Führe einen der beiden Befehle aus: Der erste ist eine Box mit
älterer Software, der zweite eine Box mit aktueller Software, die die
Anmeldung `root` / `example-password` verlangt.

```sh
.venv/bin/python -m tests.fake_box --port 8080
.venv/bin/python -m tests.fake_box --port 8080 --api-v1 \
    --username root --password example-password
```

| Pfad | Inhalt |
| --- | --- |
| `custom_components/neutrino/api.py` | Client für eine Box, der die Schnittstelle wählt, die die Box anbietet; frei von Home-Assistant-Code, wie die nächsten vier |
| `custom_components/neutrino/coreapi.py` | Die `/api/v1`-Schnittstelle: Anmeldung, Lesen, Befehle, Ereignisstrom |
| `custom_components/neutrino/control.py` | Die `/control/`-Schnittstelle älterer Software |
| `custom_components/neutrino/link.py`, `model.py` | Die HTTP-Verbindung zu einer Box und das, was beide Schnittstellen über sie sagen |
| `custom_components/neutrino/coordinator.py` | Hält den Zustand einer Box aktuell und sendet ihr Befehle |
| `custom_components/neutrino/config_flow.py` | Dialoge zum Hinzufügen einer Box und für ihre Einstellungen |
| `custom_components/neutrino/*.py` | Je Entitätsart eine Datei |
| `custom_components/neutrino/translations/` | Texte, englisch und deutsch |
| `tests/` | Testsuite und die nachgebildete Box |
| `docs/images/` | Das Icon als Vektorzeichnung und die Bildschirmfotos |

Releases entstehen von selbst: Jeder Push auf `master`, der
`custom_components/` oder `hacs.json` ändert, wird veröffentlicht, sobald Tests
und Validate für ihn bestanden haben. Der Workflow setzt die Patch-Version auf
die Zahl der Commits seit dem Tag der Versionslinie (`v0.1` für 0.1.x), den
Versions-Commit eingeschlossen, setzt das Tag und schreibt die Release-Notizen
aus den Commit-Betreffs. Ändere die Version in `manifest.json` deshalb nicht
von Hand. Eine neue Linie, etwa 0.2, startet der Workflow
*Manifest Version Line*.

Fehlerberichte und Pull Requests sind willkommen.

## Lizenz

[MIT](LICENSE)

Das Icon ist das Logo des Projekts
[Tuxbox-Neutrino](https://github.com/tuxbox-neutrino).
