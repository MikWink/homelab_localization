'use strict';

const espList = document.getElementById('esp-list');
const espConnection = document.getElementById('esp-connection');

function text(tag, content, className) {
  const element = document.createElement(tag);
  element.textContent = content;
  if (className) element.className = className;
  return element;
}

function renderEsp(data) {
    window.espSnapshot = data;
    window.dispatchEvent(new Event('esp-update'));
    espConnection.textContent = data.connected ? 'MQTT-Empfang verbunden' : 'MQTT-Empfang nicht verbunden';
    espList.replaceChildren();
    if (!data.devices.length) {
      espList.append(text('p', 'Noch keine ESP-Daten empfangen.', 'muted'));
      return;
    }
    for (const device of data.devices) {
      const row = document.createElement('div');
      row.className = 'esp-device';
      const heading = document.createElement('div');
      heading.className = 'status';
      const light = document.createElement('i');
      light.className = 'light ' + (device.status === 'online' ? 'online' : device.status === 'offline' ? 'offline' : 'unknown');
      heading.append(light, text('strong', window.floorplanAliases?.[device.name] || device.name), text('span', device.status === 'online' ? 'Online' : device.status === 'offline' ? 'Offline' : 'Unbekannt'));
      row.append(heading);
      const measurement = device.measurement;
      const description = !measurement ? 'Keine aktuelle Messung' : measurement.phone_present
        ? `Handy erkannt · ${measurement.rssi} dBm` : 'Handy nicht erkannt';
      row.append(text('p', description + (measurement ? ` · vor ${device.age_seconds} s` : ''), 'muted'));
      row.append(window.signalUI.signalBar(measurement?.phone_present ? measurement.rssi : null));
      espList.append(row);
    }
}
window.addEventListener('floorplan-aliases', () => { if (window.espSnapshot) renderEsp(window.espSnapshot); });
async function refreshEsp() {
  try {
    const response = await fetch('/api/esps', {cache: 'no-store'});
    if (!response.ok) throw new Error('API unavailable');
    const data = await response.json();
    renderEsp(data);
  } catch (_) {
    window.espSnapshot = {connected:false,devices:[]};
    window.dispatchEvent(new Event('esp-update'));
    espConnection.textContent = 'ESP-Daten nicht erreichbar';
    espList.replaceChildren(text('p', 'Keine aktuellen Daten verfügbar.', 'muted'));
  }
}
refreshEsp();
setInterval(refreshEsp, 3000);
