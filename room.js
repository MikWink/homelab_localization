'use strict';
(() => {
  const root = document.getElementById('room');
  const form = root.querySelector('#room-form'), list = root.querySelector('#room-devices');
  const position = root.querySelector('#room-position'), message = root.querySelector('#room-message');
  const device = root.querySelector('#room-device'), name = root.querySelector('#room-name'), threshold = root.querySelector('#room-threshold');
  let state = null, saving = false, editing = null;
  function node(tag, text) { const el = document.createElement(tag); el.textContent = text; return el; }
  async function save(devices) {
    if (!state || saving) return;
    saving = true;
    try {
      const res = await fetch('/api/room', {method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.token}, body:JSON.stringify({revision:state.revision, devices})});
      if (!res.ok) throw new Error(await res.text());
      message.textContent = 'Gespeichert.'; editing = null; form.reset();
      await refresh();
    } catch (e) { message.textContent = e.message; }
    finally { saving = false; }
  }
  async function refresh() {
    try {
      const res = await fetch('/api/room', {cache:'no-store'});
      if (!res.ok) throw new Error('Raumdaten nicht verfügbar.');
      state = await res.json();
      const p = state.position;
      position.textContent = p.state === 'room' ? `Geschätzter Raum: ${p.room}` : p.state === 'none' ? 'Kein Raum: alle Signale zu schwach' : 'Raum unbekannt (Messwerte fehlen oder sind nicht eindeutig)';
      list.replaceChildren();
      for (const item of state.devices) {
        const row = node('div', ''); row.className = 'status';
        const text = node('div', ''); text.className = 'signal-content';
        text.append(node('strong', `${item.device} · ${item.room}`), window.signalUI.signalBar(item.rssi, item.threshold));
        const edit = window.signalUI.iconButton('✎', `${item.device} bearbeiten`);
        edit.onclick = () => { editing = item.device; device.value = item.device; name.value = item.room; threshold.value = item.threshold; device.focus(); };
        const remove = window.signalUI.iconButton('✕', `${item.device} entfernen`);
        remove.onclick = () => { if (confirm(`Zuordnung für ${item.device} entfernen?`)) save(state.devices.filter(d => d.device !== item.device).map(({device,room,threshold}) => ({device,room,threshold}))); };
        row.append(text, edit, remove); list.append(row);
      }
      if (!state.devices.length) list.append(node('p', 'Noch keine ESPs zugeordnet.'));
    } catch (e) { position.textContent = e.message; }
  }
  form.onsubmit = e => {
    e.preventDefault();
    if (!state) return;
    const entry = {device:device.value.trim(), room:name.value.trim(), threshold:Number(threshold.value)};
    const existing = state.devices.filter(d => d.device !== editing).map(({device,room,threshold}) => ({device,room,threshold}));
    save([...existing, entry]);
  };
  refresh(); setInterval(refresh, 3000);
})();