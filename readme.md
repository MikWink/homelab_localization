# Homelab Localization

Die Webapp ordnet ESP32-Sensoren Bereichen zu und veröffentlicht eine schwellenbasierte Näherungserkennung per MQTT. Grundriss und Kalibrierung werden nicht mehr im Dashboard verwendet; bestehende SQLite-Daten bleiben unverändert.

## Bereiche und MQTT-Position

Im Dashboard unter **Areas** einen Bereichsnamen, den exakten ESP-MQTT-Namen (z. B. `esp-wohnzimmer`) und einen RSSI-Schwellenwert in dBm speichern. Jeder Bereich benötigt einen eigenen ESP; vorhandene Bereiche können bearbeitet oder entfernt werden. `-65` bedeutet: Werte **größer oder gleich -65 dBm** aktivieren den Bereich (beispielsweise -60, nicht -70). Die Schwelle muss vor Ort getestet werden; RSSI schwankt und ist keine genaue Entfernung. Es gibt aktuell keine Hysterese, daher kann der Zustand nahe der Schwelle wechseln.

Die Webapp veröffentlicht bei Änderungen und mindestens alle 10 Sekunden auf `localization/position` genau einen Textwert, mit QoS 0 und **nicht retained** (kein JSON):

- `Desk`: Name des erkannten Bereichs. Sind mehrere Bereiche aktiv, gewinnt der mit dem höchsten RSSI; bei Gleichstand der erste konfigurierte Bereich.
- `none`: mindestens ein Sensor auswertbar, keiner der auswertbaren Sensoren aktiv.
- `unknown`: keine Konfiguration oder kein Sensor auswertbar.

Die Bereichsnamen `none` und `unknown` sollten vermieden werden, da sie nicht von den entsprechenden Zuständen unterscheidbar sind. Bestehende MQTT-Empfänger müssen vom bisherigen JSON-Format auf Text umgestellt werden.

Nur Sichtungen mit `sample_age_ms` und `sample_id` aus der aktuellen ESP-Firmware werden ausgewertet; BLE-Sichtungen sind maximal 15 Sekunden aktuell. Ohne aktuelle Sichtung, bei offline ESP oder fehlender Statusmeldung ist der einzelne Bereich unbekannt, **nicht** automatisch inaktiv. Andere auswertbare Bereiche bestimmen weiterhin die Position; bei MQTT-Ausfall ist sie unbekannt. Das alte `phone_present`-Timeout allein belegt keine aktuelle RSSI-Messung. Die Konfiguration wird in SQLite im bestehenden Datenvolume gespeichert; das MQTT-Konto der Webapp braucht Lesezugriff auf ESP-Topics und Schreibzugriff auf `localization/position`.

Der Sender läuft im Webapp-Prozess, auch ohne geöffneten Browser. Wenn Broker oder App ausfallen, kann keine `unknown`-Nachricht garantiert zugestellt werden. Empfänger müssen deshalb selbst einen Timeout verwenden (z. B. 30 Sekunden seit der letzten Nachricht), um alte Zustände zu verwerfen. QoS 0 bestätigt keine Brokerannahme; Fehlversuche werden erneut versucht. Beim Start kann zunächst `unknown` erscheinen. Das Topic ist nicht retained; alte retained Nachrichten einer früheren Anwendung werden dadurch nicht automatisch gelöscht.

## Raumerkennung

Unter **Raumerkennung** jedem gewünschten ESP einen frei eingegebenen Raumnamen und einen eigenen Mindest-RSSI zuordnen. Mehrere ESPs dürfen denselben Raum nennen. Die Einstellungen sind unabhängig von den Proximity-Bereichen; derselbe ESP kann für beides verwendet werden. Unter den ESPs, deren aktueller RSSI mindestens ihrer jeweiligen Schwelle entspricht, bestimmt das stärkste Signal den Raum. Beispiel: Bei einer Schwelle von -75 dBm gilt -70 als ausreichend, -80 nicht. Das ist ein einfacher Signalvergleich, keine kalibrierte Fingerprint-Messung. Es gibt keine Glättung oder Hysterese; nahe der Grenze können Zustände springen.

Die Webapp sendet auf `localization/room` den Raumnamen als Text, `none` wenn mindestens ein Signal auswertbar ist und alle auswertbaren Signale zu schwach sind, oder `unknown` bei fehlender Konfiguration, MQTT-Ausfall, wenn kein Signal auswertbar ist oder bei Gleichstand zwischen verschiedenen Räumen. Ein einzelner online ESP mit aktueller, ausreichend starker Messung genügt zur Raumerkennung; offline ESPs oder solche ohne aktuelle Messung werden ignoriert. Fehlende Signale können allerdings nicht mit verfügbaren Signalen verglichen werden, wodurch die Zuordnung weniger zuverlässig sein kann. `none` und `unknown` sind als Raumnamen reserviert. Frische, Sendeintervall, QoS, fehlendes Retain und erforderlicher Empfänger-Timeout entsprechen `localization/position`. Das MQTT-Konto benötigt zusätzlich Schreibrechte auf `localization/room`. Die Raumkonfiguration wird getrennt in SQLite gespeichert; bestehende Proximity-Einstellungen und `localization/position` bleiben unverändert.

## ESP32-Testsketch

`esp32_code/test/test.ino` scannt nach der konfigurierten iBeacon-UUID und sendet über WLAN an den MQTT-Broker. In der Arduino IDE das passende ESP32-C6-Board und das ESP32-Boardpaket mit BLE-Unterstützung auswählen. `esp32_code/test/config.example.h` im selben Ordner als `config.h` kopieren und WLAN, Broker-IP, Broker-Konto und UUID eintragen. `config.h` ist in `.gitignore`; Zugangsdaten nicht veröffentlichen. Jeder ESP32 benötigt einen eindeutigen `DEVICE_NAME` aus Buchstaben, Ziffern, Bindestrich oder Unterstrich. Der Broker muss vom ESP aus erreichbar sein und Schreibzugriff unter `localization/<DEVICE_NAME>/#` erlauben. Die Verbindung ist unverschlüsselt und nur für ein vertrauenswürdiges Heimnetz gedacht.

Nach jeder erfolgreichen Broker-Verbindung sendet der ESP `{"event":"connected"}` an `localization/<DEVICE_NAME>/init`. Unter `.../status` steht retained `online`; bei unerwartetem Verbindungsverlust setzt der Broker über das MQTT-Last-Will `offline`. Die Erkennung des Verbindungsabbruchs kann verzögert erfolgen. Unter `.../measurement` erscheint etwa alle fünf Sekunden `{"phone_present":true,"rssi":-67}`; nach 30 Sekunden ohne Sichtung wird `phone_present` zu `false` und `rssi` zu `null`. Die Messung ist nicht retained und QoS 0: Es gibt keine Zustellbestätigung. Die Init-Nachricht bedeutet Verbindung, nicht zwingend einen Neustart.

Die Webapp abonniert `localization/+/status` und `localization/+/measurement` über das bestehende Broker-Konto. Dieses benötigt **Leserechte** auf diese Topics; reine Schreibrechte reichen nicht. Die Anzeige aktualisiert sich alle drei Sekunden. Nach 20 Sekunden ohne Messung wird diese als nicht aktuell angezeigt. Bei Verlust der Broker-Verbindung ist der Gerätestatus unbekannt; nach Wiederverbindung werden retained Statusmeldungen und neue Messungen abgewartet. Ein retained `online` ist nur der zuletzt vom Broker bekannte Status und keine unabhängige Verfügbarkeitsprüfung. Empfangene Messungen liegen nur im Arbeitsspeicher und gehen beim Neustart verloren. Nach einem Neustart erscheinen Geräte mit retained Status sofort und neue Messungen nach deren nächster Veröffentlichung. Ohne JavaScript ist die Live-Anzeige nicht verfügbar.

Die LED-Steuerung ist zunächst deaktiviert (`LED_PIN -1`), weil Pin und Polarität der internen LED je nach C6-Board variieren und eine Betriebs- oder Lade-LED nicht zwingend steuerbar ist. Nach Prüfung des Schaltplans kann in `config.h` der GPIO und mit `LED_ON_LEVEL` die Polarität eingestellt werden. Für eine normale GPIO-LED: drei kurze Blinkzeichen bei MQTT-Verbindung, danach dauerhaft an bei erkanntem Handy und aus ohne Erkennung. Eine adressierbare RGB-LED benötigt eine andere Ansteuerung. Im seriellen Monitor mit 115200 Baud sind Verbindungs- und Messmeldungen sichtbar.

## Grundriss-Editor

Im Dashboard **„Grundriss bearbeiten“** wählen, um den bildschirmfüllenden Editor zu öffnen. Mit **„+ Raum zeichnen“** beginnen und die erste Ecke frei auf der Zeichenfläche anklicken. Für jede Wand in ihre Richtung klicken und im Dialog die Länge in Zentimetern eingeben. Aufeinanderfolgende Wände müssen rechtwinklig zueinander stehen. Zum Schließen die erste Ecke anklicken: Wenn eine rechtwinklige Verbindung möglich ist, wird die letzte Wand automatisch ergänzt und der Raumname abgefragt. Benachbarte Räume dürfen gemeinsame Wände haben, sich aber nicht überlappen. Änderungen müssen ausdrücklich gespeichert werden; Speichern oder Verwerfen führt zurück zum Dashboard. Räume können ausgewählt und gelöscht werden; zum Ändern ihrer Form müssen sie derzeit gelöscht und neu gezeichnet werden.

### ESPs im Grundriss

Im Editor einen Raum anklicken und **„+ ESP platzieren“** wählen. Ungefähr auf die Position im Raum klicken, den MQTT-Gerätenamen (z. B. `esp-küche`) und einen Anzeigenamen eingeben. Der MQTT-Name muss exakt dem Topic unter `localization/` entsprechen; er verknüpft die Position mit den Live-Messungen. Danach die Abstände in Zentimetern zur jeweils nächsten senkrechten und waagerechten Wand eingeben. Die Position muss im Raum bleiben und die Wände müssen dort weiterhin die nächsten ihrer jeweiligen Richtung sein. Anschließend **„Änderungen speichern“** wählen. Der Anzeigename erscheint auch in der ESP-Statusliste. Über dem Punkt zeigen Hover bzw. Tastaturfokus die aktuellen Status- und Messdaten. Zum Umpositionieren den ESP im Editor auswählen, entfernen und erneut platzieren. Beim Löschen eines Raums werden seine ESP-Platzierungen mitgelöscht; MQTT-Geräte selbst bleiben unverändert.

ESP-Platzierungen werden zusammen mit dem Grundriss versioniert und gespeichert. Ältere Grundrisse ohne Platzierungen bleiben lesbar. Ältere App-Versionen können Grundrisse mit ESP-Platzierungen jedoch möglicherweise nicht mehr speichern; vor einem Rollback die Datenbank sichern.

Die Zeichenfläche umfasst aktuell 20 × 15 Meter und lässt sich nicht verschieben oder zoomen. Der Grundriss liegt in der bestehenden SQLite-Datenbank im Docker-Volume und überlebt Container-Updates. Bei gleichzeitiger Bearbeitung erkennt die App konkurrierende Speichervorgänge; in diesem Fall die Seite neu laden. Zonen, ESP-Standorte und Kalibrierpunkte sind noch nicht implementiert.

## MQTT einrichten

Die Webapp verwendet MQTT 3.1.1 mit Benutzername und Passwort und unverschlüsselter TCP-Verbindung. Sie ist für ein vertrauenswürdiges Heimnetz gedacht; MQTT über TLS wird derzeit nicht unterstützt. Ein eigenes Broker-Konto mit Schreibrechten ausschließlich für `localization/#` ist empfohlen. Die App ist ohne Anmeldung erreichbar: Jeder mit Zugriff kann Nachrichten senden und den gespeicherten Verlauf lesen. Nicht ins Internet freigeben.

Das bestehende Docker-Volume wurde vor dieser App-Version möglicherweise als root angelegt. **Vor dem Update** einmalig auf dem Pi die Eigentümerschaft für den unprivilegierten Container-Benutzer setzen (das Volume wird dabei nicht gelöscht):

```sh
sudo docker run --rm --user root -v localization_web_data:/data ghcr.io/mikwink/homelab_localization:latest chown 65534:65534 /data
```

Die Zugangsdaten werden direkt auf dem Pi im Volume abgelegt, nicht im Repository. Auf dem Pi das Volume-Verzeichnis ermitteln und die Datei als root anlegen:

```sh
sudo docker volume inspect localization_web_data --format '{{ .Mountpoint }}'
```

Im ausgegebenen Verzeichnis eine Datei `config.json` mit folgendem Inhalt erstellen; Werte durch deine eigenen ersetzen:

```json
{"host":"host.docker.internal","port":1883,"username":"DEIN_BENUTZER","password":"DEIN_PASSWORT"}
```

Die Datei muss für UID 65534 lesbar und für andere nicht lesbar sein, z. B. mit `sudo chown 65534:65534 <VOLUME-PFAD>/config.json` und `sudo chmod 600 <VOLUME-PFAD>/config.json`. Der Broker muss Verbindungen von der Docker-Bridge annehmen; falls er nur auf `127.0.0.1` lauscht, funktioniert `host.docker.internal` nicht. Eine Firewall und Broker-ACLs sollten den Zugang einschränken. Die Konfiguration wird bei jedem Verbindungsversuch neu gelesen.

Ein erfolgreicher QoS-0-Sendeversuch bedeutet nur, dass die Nachricht an die TCP-Verbindung geschrieben wurde; weder Broker-Annahme noch Verarbeitung durch Home Assistant sind damit bestätigt. Fehlschläge können eine unklare Zustellung haben. Der Verlauf enthält vollständige Nachrichten, wird nicht automatisch gelöscht und zeigt die letzten 100 Einträge; das Docker-Volume ist kein Backup.

## Build und Deployment

Ein Push auf `main` startet Tests und veröffentlicht bei Erfolg ein ARM64-Image unter `ghcr.io/mikwink/homelab_localization:latest` sowie unter dem Commit-SHA. GitHub Packages kann das Paket zunächst privat anlegen: Nach dem ersten erfolgreichen Workflow das Paket in GitHub Packages ausdrücklich **öffentlich** schalten und einen anonymen Pull überprüfen. Die Workflow-Berechtigung für Packages muss aktiviert sein. Es werden keine GitHub-Zugangsdaten auf dem Pi benötigt, wenn das Image öffentlich ist.

Der Pi fragt das Image minütlich ab. Der Updater identifiziert Images anhand ihrer lokalen unveränderlichen Image-ID, speichert den Zustand unter `/var/lib/localization-deploy/` und startet nur das Compose-Projekt `localization`. Schlägt der Healthcheck innerhalb von 90 Sekunden fehl, wird auf die letzte erfolgreiche Version zurückgerollt. Eine fehlgeschlagene Image-ID wird bis zu einem anderen Image oder manuellem Reset nicht erneut versucht. Bei der Erstinstallation gibt es kein vorheriges Image; ein fehlgeschlagener Container wird entfernt. Nach einem unterbrochenen Update versucht der nächste Lauf zunächst einen Rollback. Ein MQTT-Ausfall beeinflusst den Healthcheck nicht.

### Einmalige Einrichtung auf dem Pi

Voraussetzungen: Raspberry Pi OS 64 Bit, Docker mit Compose-Plugin, Python 3, systemd und Internetzugriff. Erst den Code committen und auf `main` pushen, den Workflow erfolgreich abschließen lassen und das Image öffentlich schalten. Dann auf dem Pi:

```sh
sudo git clone https://github.com/MikWink/homelab_localization.git /opt/homelab-localization
sudo install -m 644 /opt/homelab-localization/deploy/localization-update.service /etc/systemd/system/
sudo install -m 644 /opt/homelab-localization/deploy/localization-update.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now localization-update.timer
sudo systemctl start localization-update.service
sudo systemctl status localization-update.service --no-pager
```

Danach ist die Startseite unter `http://<pi-ip>:8000/` erreichbar. Keine Portfreigabe ins Internet einrichten: Die Anwendung besitzt keine Anmeldung. Docker veröffentlicht den Port standardmäßig auf allen Host-Schnittstellen; den Zugriff bei Bedarf durch Netzwerk-/Firewall-Regeln einschränken. Der systemd-Dienst läuft als root und führt Docker-Befehle aus; Repository und Dateien unter `/opt/homelab-localization` müssen vor Änderungen durch nicht vertrauenswürdige Benutzer geschützt sein.

**Wichtig:** Automatisch aktualisiert wird das **Container-Image**, nicht der auf dem Pi installierte Updater oder die Compose-Datei. Änderungen in `deploy/` müssen nach Prüfung separat nach `/opt/homelab-localization/deploy/` übernommen werden; bei geänderten systemd-Units diese erneut nach `/etc/systemd/system/` installieren und `sudo systemctl daemon-reload` ausführen. Konfigurationsänderungen der Compose-Datei werden erst beim nächsten Deployment angewandt. Es gibt derzeit keine automatische Synchronisierung dieser Dateien.

### Betrieb

```sh
# Verlauf und Timer
sudo journalctl -u localization-update.service -n 100 --no-pager
systemctl list-timers localization-update.timer
# Aktuellen Updatezustand ansehen
sudo cat /var/lib/localization-deploy/state.json
```

Um eine gesperrte fehlerhafte Version erneut zu versuchen, zuerst den Timer anhalten und sicherstellen, dass kein Update läuft; dann nur den Eintrag `failed` aus der JSON-Datei entfernen und den Timer wieder starten. `current` und ein eventuell vorhandenes `pending` nicht löschen. Beispiel:

```sh
sudo systemctl stop localization-update.timer
sudo systemctl stop localization-update.service
sudo python3 -c 'import json,os; p="/var/lib/localization-deploy/state.json"; s=json.load(open(p)); s.pop("failed",None); t=p+".tmp"; open(t,"w").write(json.dumps(s)+"\n"); os.replace(t,p)'
sudo systemctl start localization-update.timer
sudo systemctl start localization-update.service
```

Der Rollback benötigt das bisherige Image im lokalen Docker-Cache. Keine automatischen Image-Prune-Jobs verwenden, die dieses Image löschen. Das Volume `localization_web_data` überlebt Container-Updates, ist aber kein Backup. Spätere Datenbankmigrationen müssen mit älteren App-Versionen kompatibel sein. MQTT-Zugangsdaten gehören niemals ins öffentliche Repository oder Image.

## Lokale Prüfung

```sh
python3 -m unittest discover -s tests -v
WEB_IMAGE=example:latest docker compose -f deploy/compose.yaml config
```
