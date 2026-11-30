'use strict';
(() => {
  const root = document.getElementById('calibration');
  const room = root.querySelector('#cal-room'), point = root.querySelector('#cal-point');
  const height = root.querySelector('#cal-height'), instructions = root.querySelector('#cal-instructions');
  const status = root.querySelector('#cal-status'), estimate = root.querySelector('#cal-estimate');
  let state = null, busy = false, finishing = false;
  function options(select, entries) {
    const previous = select.value;
    select.replaceChildren();
    entries.forEach((label, i) => { const opt = document.createElement('option'); opt.value = i; opt.textContent = label; select.append(opt); });
    if ([...select.options].some(o => o.value === previous)) select.value = previous;
  }
  function showPoint() {
    if (!state) return;
    const index = Number(room.value), grid = state.grids[index] || [];
    options(point, grid.map((p, i) => `Punkt ${i+1} (${p.point[0]} / ${p.point[1]} m)`));
    const p = grid[Number(point.value)];
    instructions.textContent = p ? `Handy: ${p.walls.map(w => `${w.distance_cm} cm von der Wand ${w.direction}`).join(', ')}; Höhe ${height.value} cm über dem Boden.` : 'Keine Punkte für diesen Raum verfügbar.';
    window.dispatchEvent(new CustomEvent('calibration-point', {detail: p?.point || null}));
  }
  async function post(action, payload = {}) {
    const response = await fetch('/api/calibration/' + action, {method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.token}, body:JSON.stringify(payload)});
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }
  async function refresh() {
    try {
      const response = await fetch('/api/calibration', {cache:'no-store'});
      if (!response.ok) throw new Error('Kalibrierung nicht erreichbar.');
      state = await response.json();
      options(room, state.rooms.map(r => r.name));
      showPoint();
      const current = state.session;
      room.disabled = point.disabled = height.disabled = !!current;
      root.querySelector('#cal-start').disabled = !!current || !state.grids[Number(room.value)]?.length || busy;
      root.querySelector('#cal-cancel').disabled = !current || busy;
      if (current) status.textContent = `Messung läuft bei ${current.point[0]} / ${current.point[1]} m, Höhe ${current.height_cm} cm: noch ${current.remaining} Sekunden. Handy ruhig liegen lassen.`;
      else if (!busy && !status.dataset.message) status.textContent = `${state.points.length} Kalibrierpunkte gespeichert.`;
      const e = state.estimate;
      estimate.textContent = e.status === 'estimated' ? `Geschätzte Position: ${state.rooms[e.room]?.name || 'Raum'}, ${e.point[0]} / ${e.point[1]} m. Interpolierte Schätzung, keine genaue Messung.` : `Position unbekannt: ${e.reason}`;
      window.dispatchEvent(new CustomEvent('calibration-estimate', {detail:e}));
      if (current && current.remaining === 0 && !finishing) {
        finishing = true;
        try { await post('finish'); status.dataset.message='1'; status.textContent='Messung gespeichert. Nächsten Punkt wählen.'; }
        catch(error) { status.dataset.message='1'; status.textContent=error.message; }
        finally { finishing=false; }
      }
    } catch (error) {
      status.textContent=error.message;
      window.dispatchEvent(new CustomEvent('calibration-estimate', {detail:{status:'unknown'}}));
    }
  }
  room.addEventListener('change', showPoint); point.addEventListener('change', showPoint); height.addEventListener('input', showPoint);
  root.querySelector('#cal-start').onclick = async () => {
    busy=true; status.dataset.message='';
    try { await post('start',{room:Number(room.value),index:Number(point.value),height_cm:Number(height.value)}); }
    catch(error) { status.dataset.message='1'; status.textContent=error.message; }
    finally { busy=false; refresh(); }
  };
  root.querySelector('#cal-cancel').onclick = async () => {
    busy=true;
    try { await post('cancel'); status.dataset.message='1'; status.textContent='Messung abgebrochen.'; }
    catch(error) { status.textContent=error.message; }
    finally { busy=false; refresh(); }
  };
  refresh(); setInterval(refresh, 3000);
})();
