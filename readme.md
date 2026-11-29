# Homelab Localization

Die Webapp zeigt den MQTT-Verbindungsstatus, sendet Testnachrichten unter `localization/` und speichert den Sendeverlauf in SQLite. Fingerprinting und ESP32-Anbindung sind noch nicht implementiert.

## Grundriss-Editor

Im Dashboard **„Grundriss bearbeiten“** und dann **„+ Raum zeichnen“** wählen. Ecken nacheinander auf dem Raster anklicken; Wände müssen waagerecht oder senkrecht sein. Mit einem Klick auf die erste Ecke den Raum schließen und benennen. Benachbarte Räume dürfen gemeinsame Wände haben, sich aber nicht überlappen. Änderungen müssen ausdrücklich gespeichert werden. Räume können ausgewählt und gelöscht werden; zum Ändern ihrer Form müssen sie derzeit gelöscht und neu gezeichnet werden.

Die Rasterweite ist in Metern einstellbar. Bereits gezeichnete Koordinaten bleiben beim Ändern der Rasterweite erhalten. Die Zeichenfläche umfasst aktuell 20 × 15 Meter und lässt sich nicht verschieben oder zoomen. Der Grundriss liegt in der bestehenden SQLite-Datenbank im Docker-Volume und überlebt Container-Updates. Bei gleichzeitiger Bearbeitung erkennt die App konkurrierende Speichervorgänge; in diesem Fall die Seite neu laden. Zonen, ESP-Standorte und Kalibrierpunkte sind noch nicht implementiert.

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
