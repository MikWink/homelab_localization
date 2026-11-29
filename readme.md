# Homelab Localization

Grundgerüst für eine auf einem Raspberry Pi betriebene Localization-Webapp. Aktuell zeigt die Anwendung **nur eine Startseite**; MQTT, Fingerprinting und ESP32-Anbindung sind noch nicht implementiert.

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
