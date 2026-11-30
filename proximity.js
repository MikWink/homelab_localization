'use strict';
(() => {
  const root = document.getElementById('proximity');
  const form = root.querySelector('#area-form'), list = root.querySelector('#areas');
  const message = root.querySelector('#area-message'), position = root.querySelector('#position');
  const name = root.querySelector('#area-name'), device = root.querySelector('#area-device'), threshold = root.querySelector('#area-threshold');
  let state = null, saving = false, editingDevice = null;
  function node(tag, text) { const el = document.createElement(tag); el.textContent = text; return el; }
  async function save(areas) {
    if (!state || saving) return;
    saving = true;
    try {
      const res = await fetch('/api/proximity', {method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.token},body:JSON.stringify({revision:state.revision,areas})});
      if (!res.ok) throw new Error(await res.text());
      message.textContent = 'Saved.';
      editingDevice = null;
      form.reset();
      await refresh();
    } catch (e) { message.textContent = e.message; }
    finally { saving = false; }
  }
  async function refresh() {
    try {
      const res = await fetch('/api/proximity',{cache:'no-store'});
      if (!res.ok) throw new Error('Area data unavailable');
      state = await res.json();
      const p = state.position;
      position.textContent = p.state === 'area' ? `Current area: ${p.area}` : p.state === 'ambiguous' ? `Multiple areas active: ${p.areas.join(', ')}` : p.state === 'none' ? 'No area active' : 'Position unknown (missing or stale sensor data)';
      list.replaceChildren();
      for (const area of state.areas) {
        const row = node('div', ''); row.className='status';
        const text = node('div', `${area.name} · ${area.device} · threshold ${area.threshold} dBm · ${area.state} · ${area.rssi === null ? 'no fresh RSSI' : area.rssi + ' dBm'}`);
        const edit = node('button','Edit'); edit.type='button'; edit.className='secondary';
        edit.onclick=()=>{editingDevice=area.device;name.value=area.name;device.value=area.device;threshold.value=area.threshold;name.focus();};
        const remove = node('button','Remove'); remove.type='button'; remove.className='secondary';
        remove.onclick=()=>{if(confirm(`Remove area ${area.name}?`)) save(state.areas.filter(a=>a.device!==area.device).map(({name,device,threshold})=>({name,device,threshold})));};
        row.append(text,edit,remove); list.append(row);
      }
      if (!state.areas.length) list.append(node('p','No areas configured yet.'));
    } catch(e) { position.textContent=e.message; }
  }
  form.onsubmit = e => {
    e.preventDefault();
    if (!state) return;
    const entry={name:name.value.trim(),device:device.value.trim(),threshold:Number(threshold.value)};
    const existing=state.areas.filter(a=>a.device!==editingDevice).map(({name,device,threshold})=>({name,device,threshold}));
    save([...existing,entry]);
  };
  window.addEventListener('esp-update',()=>{
    const choices=root.querySelector('#known-esps'); choices.replaceChildren();
    for(const esp of window.espSnapshot?.devices || []) {const opt=document.createElement('option'); opt.value=esp.name; choices.append(opt);}
  });
  refresh(); setInterval(refresh,3000);
})();
