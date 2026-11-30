// Choose the largest horizontal interior band. Unlike the centroid, its centre
// remains inside concave orthogonal rooms. Its width also bounds the label.
function roomLabelBounds(points) {
  points = points.filter((p, i) => {
    const prev = points[(i + points.length - 1) % points.length], next = points[(i + 1) % points.length];
    return !((prev[0] === p[0] && p[0] === next[0]) || (prev[1] === p[1] && p[1] === next[1]));
  });
  const ys = [...new Set(points.map(p => p[1]))].sort((a, b) => a - b);
  let best = null;
  for (let i = 0; i < ys.length - 1; i++) {
    const y = (ys[i] + ys[i + 1]) / 2;
    const crossings = [];
    for (let j = 0; j < points.length; j++) {
      const a = points[j], b = points[(j + 1) % points.length];
      if (a[0] === b[0] && y > Math.min(a[1], b[1]) && y < Math.max(a[1], b[1])) crossings.push(a[0]);
    }
    crossings.sort((a, b) => a - b);
    for (let j = 0; j + 1 < crossings.length; j += 2) {
      const width = crossings[j + 1] - crossings[j], height = ys[i + 1] - ys[i];
      const candidate = {x: (crossings[j] + crossings[j + 1]) / 2, y, width, height};
      if (!best || width * height > best.width * best.height) best = candidate;
    }
  } 
  return best;
}
// Convert an explicitly measured wall to metre coordinates on the selected axis.
function nextWallPoint(draft, x, y, lengthCm) {
  if (!draft.length || !Number.isFinite(lengthCm) || lengthCm <= 0) throw new Error('Bitte eine Wandlänge größer als 0 cm eingeben.');
  const last = draft[draft.length - 1];
  const dx = x - last[0], dy = y - last[1];
  if (Math.abs(dx) < 0.000001 && Math.abs(dy) < 0.000001) throw new Error('Klicke in die gewünschte Richtung.');
  const horizontal = Math.abs(dx) >= Math.abs(dy);
  if (draft.length > 1) {
    const previous = draft[draft.length - 2];
    if ((previous[1] === last[1]) === horizontal) throw new Error('Die nächste Wand muss im 90°-Winkel zur vorherigen Wand verlaufen.');
  }
  const point = horizontal ? [last[0] + Math.sign(dx) * lengthCm / 100, last[1]] : [last[0], last[1] + Math.sign(dy) * lengthCm / 100];
  const rounded = point.map(v => Number(v.toFixed(6)));
  if (rounded[0] < 0 || rounded[0] > 20 || rounded[1] < 0 || rounded[1] > 15) throw new Error('Die Wand liegt außerhalb der Zeichenfläche (20 × 15 m).');
  if (rounded[0] === last[0] && rounded[1] === last[1]) throw new Error('Die Wandlänge ist zu klein.');
  return rounded;
}
function canCloseRoom(draft) {
  if (draft.length < 4) return false;
  const first = draft[0], second = draft[1], last = draft[draft.length - 1], previous = draft[draft.length - 2];
  const horizontal = first[1] === last[1] && first[0] !== last[0];
  const vertical = first[0] === last[0] && first[1] !== last[1];
  return (horizontal || vertical) && ((previous[1] === last[1]) !== horizontal) && ((first[1] === second[1]) !== horizontal);
}
function nearestWalls(points, point) {
  return [0,1].map(axis => {
    let best = null;
    points.forEach((a, i) => {
      const b = points[(i+1)%points.length];
      if (a[axis] !== b[axis] || point[1-axis] < Math.min(a[1-axis],b[1-axis]) || point[1-axis] > Math.max(a[1-axis],b[1-axis])) return;
      const distance = Math.abs(point[axis]-a[axis]);
      if (!best || distance < best.distance) best = {index:i, distance, coordinate:a[axis]};
    });
    return best;
  });
}
function pointInside(points, x, y) {
  let inside = false;
  points.forEach((a,i) => { const b=points[(i+1)%points.length]; if ((a[1]>y)!==(b[1]>y) && x<a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])) inside=!inside; });
  return inside;
}
function deviceFromDistances(points, approximate, cm) {
  const walls=nearestWalls(points,approximate);
  if (!walls[0] || !walls[1] || !pointInside(points,...approximate)) throw new Error('Bitte innerhalb eines Raums klicken.');
  if (cm.some(v => !Number.isFinite(v) || v <= 0)) throw new Error('Abstände müssen größer als 0 cm sein.');
  const point=walls.map((wall,i)=>Number((wall.coordinate+Math.sign(approximate[i]-wall.coordinate)*cm[i]/100).toFixed(6)));
  const actual=nearestWalls(points,point);
  if (!pointInside(points,...point) || actual.some((wall,i)=>!wall || Math.abs(wall.distance-cm[i]/100)>1e-6 || points[walls[i].index][i] !== wall.coordinate)) throw new Error('Die Position liegt außerhalb des Raums oder die ausgewählten Wände sind nicht mehr die nächsten.');
  return {point, walls:walls.map(w=>w.index), distances:point.map((v,i)=>Number(Math.abs(v-walls[i].coordinate).toFixed(6)))};
}
if (typeof module !== 'undefined') module.exports = {roomLabelBounds, nextWallPoint, canCloseRoom, nearestWalls, pointInside, deviceFromDistances};
if (typeof document !== 'undefined')
(() => {
  'use strict';
  const root = document.getElementById('floorplan');
  const ns = 'http://www.w3.org/2000/svg';
  root.innerHTML = `<style>
  .fp-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin-top:14px}.fp-toolbar button{margin:0}.fp-toolbar input{width:100px}.fp-toolbar label{margin:0}.fp-secondary{background:#26354e;color:#e9eeff}.fp-danger{background:#633342;color:white}.fp-canvas{display:block;width:100%;height:auto;max-height:600px;touch-action:manipulation;margin:20px auto}.fp-canvas[hidden]{display:none}.fp-canvas.edit{cursor:crosshair;background:#0b1422;border:1px solid #2c3a50;border-radius:12px}.fp-editor-card.editing{position:fixed;inset:0;z-index:1000;background:#111827;padding:18px 24px;overflow:auto;display:flex;flex-direction:column}.fp-editor-card.editing .fp-canvas{flex:1;min-height:250px;max-height:none;width:100%;margin:10px auto}.fp-editor-card.editing #fp-edit{display:none}body.fp-editing{overflow:hidden}.fp-hint[hidden]{display:none}.fp-empty{text-align:center;padding:90px 20px;color:#929eb5}.fp-message{min-height:1.5em;color:#a6b4cc}.fp-room{cursor:pointer}.fp-room:hover{fill:#536b9d}.fp-selected{stroke:#aab7ff!important;stroke-width:.12!important}.fp-list{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}.fp-list button{margin:0}.fp-error{color:#ff9eaa}.fp-hint{color:#9cabc4;font-size:13px}</style>
  <div class="fp-editor-card"><div class="fp-toolbar"><button id="fp-edit" type="button">⚙ Grundriss bearbeiten</button><span id="fp-state" class="badge">Ansicht</span></div>
  <svg class="fp-canvas" viewBox="0 0 20 15" role="img" aria-label="Grundriss"></svg>
  <div class="fp-empty" hidden>Noch kein Grundriss. Wähle „Grundriss bearbeiten“, um Räume zu zeichnen.</div>
  <p class="fp-hint" hidden>Zeichenfläche: 20 × 15 m. Erste Ecke anklicken, dann für jede Wand in ihre Richtung klicken und die Länge in cm eingeben. Zum Schließen die erste Ecke anklicken. Wände stehen im 90°-Winkel.</p>
  <div id="fp-controls" hidden><div class="fp-toolbar"><button class="fp-secondary" id="fp-new" type="button">+ Raum zeichnen</button><button class="fp-secondary" id="fp-undo" type="button">Letzte Ecke zurück</button><button class="fp-danger" id="fp-delete" type="button">Raum löschen</button><button class="fp-secondary" id="fp-device" type="button">+ ESP platzieren</button><button class="fp-danger" id="fp-device-delete" type="button">ESP entfernen</button><button id="fp-save" type="button">Änderungen speichern</button><button class="fp-secondary" id="fp-cancel" type="button">Verwerfen</button></div><div class="fp-list" id="fp-list"></div></div><p class="fp-message" aria-live="polite"></p></div>`;
  const svg = root.querySelector('svg'), controls = root.querySelector('#fp-controls');
  const state = root.querySelector('#fp-state'), message = root.querySelector('.fp-message');
  const list = root.querySelector('#fp-list');
  const card = root.querySelector('.fp-editor-card'), hint = root.querySelector('.fp-hint'), empty = root.querySelector('.fp-empty');
  function setEditing(value) { editing=value; controls.hidden=!value; hint.hidden=!value; svg.classList.toggle('edit', value); card.classList.toggle('editing', value); document.body.classList.toggle('fp-editing', value); state.textContent=value?'Bearbeiten':'Ansicht'; }
  let plan, revision, editing = false, selected = -1, selectedDevice = null, placing = false, draft = null, dirty = false;
  function publishAliases() { window.floorplanAliases=Object.fromEntries((plan.devices || []).map(d=>[d.id,d.name])); window.dispatchEvent(new Event('floorplan-aliases')); }
  function deviceInfo(device) {
    const live=(window.espSnapshot?.devices || []).find(d=>d.name===device.id);
    const status=live?.status==='online'?'Online':live?.status==='offline'?'Offline':'Unbekannt';
    const m=live?.measurement;
    return `${device.name} (${device.id})\n${status}\n${!m?'Keine aktuelle Messung':m.phone_present?`Handy erkannt · ${m.rssi} dBm · vor ${live.age_seconds} s`:`Handy nicht erkannt · vor ${live.age_seconds} s`}`;
  }
  function updateDeviceTitles() { svg.querySelectorAll('[data-device-id]').forEach(el=>{const d=(plan?.devices||[]).find(item=>item.id===el.dataset.deviceId); if(d) { el.querySelector('title').textContent=deviceInfo(d); el.setAttribute('aria-label',deviceInfo(d)); }}); }
  window.addEventListener('esp-update',updateDeviceTitles);
  const show = (text, error = false) => { message.textContent = text; message.classList.toggle('fp-error', error); };
  function element(tag, attrs) { const el = document.createElementNS(ns, tag); for (const [k,v] of Object.entries(attrs)) el.setAttribute(k, v); return el; }
  let calibrationPoint=null, estimatedPosition=null;
  window.addEventListener('calibration-point', e=>{calibrationPoint=e.detail; if(plan) render();});
  window.addEventListener('calibration-estimate', e=>{estimatedPosition=e.detail; if(plan) render();});
  function render() {
    svg.replaceChildren();
    empty.hidden = editing || plan.rooms.length > 0;
    svg.toggleAttribute('hidden', !editing && !plan.rooms.length);
    if (editing) {
      svg.setAttribute('viewBox', '0 0 20 15');
    } else if (plan.rooms.length) {
      const points = plan.rooms.flatMap(room => room.points);
      const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
      const minX = Math.min(...xs), minY = Math.min(...ys);
      svg.setAttribute('viewBox', `${minX-.35} ${minY-.35} ${Math.max(...xs)-minX+.7} ${Math.max(...ys)-minY+.7}`);
    } else svg.setAttribute('viewBox', '0 0 20 15');
    plan.rooms.forEach((room, index) => {
      const polygon = element('polygon',{points:room.points.map(p=>p.join(',')).join(' '),fill:'#283c60',stroke:'#8298d3','stroke-width':'.07',class:'fp-room'+(selected===index?' fp-selected':'')});
      polygon.addEventListener('click', e=>{ if(editing && draft===null && !placing){e.stopPropagation();selected=index;selectedDevice=null;render();show('Raum ausgewählt: '+room.name);} }); svg.append(polygon);
      const bounds=roomLabelBounds(room.points);
      if (bounds) {
        const size=Math.min(.42, bounds.height*.55, bounds.width*.8 / Math.max(1, [...room.name].length*.65));
        const label=element('text',{x:bounds.x,y:bounds.y,fill:'#e1eaff',opacity:'.48','font-size':size,'text-anchor':'middle','dominant-baseline':'central','pointer-events':'none'});
        label.textContent=room.name; svg.append(label);
        // Browser text metrics account for wide characters and proportional fonts.
        if (label.getComputedTextLength() > bounds.width*.8) {
          label.setAttribute('textLength', bounds.width*.8); label.setAttribute('lengthAdjust', 'spacingAndGlyphs');
        }
      }
    });
    (plan.devices || []).forEach(device=>{
      const group=element('g',{'data-device-id':device.id,tabindex:'0',role:'img','aria-label':deviceInfo(device)});
      const title=element('title',{});title.textContent=deviceInfo(device);group.append(title);
      group.append(element('circle',{cx:device.point[0],cy:device.point[1],r:'.18',fill:selectedDevice===device.id?'#ffe08a':'#63e6c0',stroke:'#0b1422','stroke-width':'.06'}));
      group.addEventListener('click',e=>{if(editing && !placing && draft===null){e.stopPropagation();selectedDevice=device.id;selected=-1;render();show('ESP ausgewählt: '+device.name);}});
      svg.append(group);
    });
    if (!editing && calibrationPoint) {
      svg.append(element('circle',{cx:calibrationPoint[0],cy:calibrationPoint[1],r:'.15',fill:'none',stroke:'#ffc46b','stroke-width':'.06','pointer-events':'none'}));
    }
    if (!editing && estimatedPosition?.status==='estimated') {
      estimatedPosition.candidates.forEach(p=>svg.append(element('circle',{cx:p[0],cy:p[1],r:'.24',fill:'#a78bfa',opacity:'.25','pointer-events':'none'})));
      svg.append(element('circle',{cx:estimatedPosition.point[0],cy:estimatedPosition.point[1],r:'.15',fill:'#c4b5fd',stroke:'#fff','stroke-width':'.04','pointer-events':'none'}));
    }
    if (draft && draft.length) {
      svg.append(element('polyline',{points:draft.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#63e6c0','stroke-width':'.09'}));
      draft.forEach((p,i)=>svg.append(element('circle',{cx:p[0],cy:p[1],r:i===0?'.16':'.1',fill:i===0?'#63e6c0':'#fff', 'data-start':i===0?'true':'false'})));
    }
    list.replaceChildren();
    plan.rooms.forEach((room,i)=>{const b=document.createElement('button');b.type='button';b.className='fp-secondary';b.textContent=room.name;b.addEventListener('click',()=>{selected=i;selectedDevice=null;placing=false;draft=null;render();show('Raum ausgewählt: '+room.name);});list.append(b);});
  }
  async function load() {
    const res=await fetch('/api/floorplan'); if(!res.ok) throw new Error('Grundriss konnte nicht geladen werden.');
    const data=await res.json();plan=data.plan;plan.devices ||= [];revision=data.revision;selected=-1;selectedDevice=null;placing=false;draft=null;dirty=false;publishAliases();render();
  }
  root.querySelector('#fp-edit').onclick=()=>{setEditing(true);render();show('„Raum zeichnen“ wählen, dann die erste Ecke anklicken.');};
  root.querySelector('#fp-new').onclick=()=>{selected=-1;selectedDevice=null;placing=false;draft=[];render();show('Erste Ecke auf der Zeichenfläche auswählen.');};
  root.querySelector('#fp-undo').onclick=()=>{if(draft && draft.length){draft.pop();render();}};
  root.querySelector('#fp-delete').onclick=()=>{if(selected<0){show('Wähle zuerst einen Raum.',true);return;} if(confirm('Raum „'+plan.rooms[selected].name+'“ und seine ESP-Platzierungen aus dem Entwurf löschen?')){plan.rooms.splice(selected,1);plan.devices=plan.devices.filter(d=>d.room!==selected).map(d=>({...d,room:d.room>selected?d.room-1:d.room}));selected=-1;dirty=true;render();show('Raum im Entwurf gelöscht. Zum Übernehmen speichern.');}};
  root.querySelector('#fp-device').onclick=()=>{if(draft!==null){show('Bitte zuerst den Raum fertig zeichnen.',true);return;} if(selected<0){show('Wähle zuerst einen Raum.',true);return;} placing=true;selectedDevice=null;show('Klicke ungefähr auf die ESP-Position innerhalb des ausgewählten Raums.');};
  root.querySelector('#fp-device-delete').onclick=()=>{if(!selectedDevice){show('Wähle zuerst einen ESP im Grundriss.',true);return;} plan.devices=plan.devices.filter(d=>d.id!==selectedDevice);selectedDevice=null;dirty=true;render();show('ESP-Platzierung entfernt. Zum Übernehmen speichern.');};
  root.querySelector('#fp-cancel').onclick=async()=>{if((dirty || (draft && draft.length))&&!confirm('Ungespeicherte Änderungen verwerfen?'))return;try{await load();setEditing(false);render();show('');}catch(e){show(e.message,true);}};
  svg.addEventListener('click', e=>{
    if(!editing||(!placing && draft===null))return;
    const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;const pos=p.matrixTransform(svg.getScreenCTM().inverse());
    if(pos.x<0||pos.y<0||pos.x>20||pos.y>15)return;
    if(placing){
      const points=plan.rooms[selected].points, approximate=[pos.x,pos.y], walls=nearestWalls(points,approximate);
      if(!pointInside(points,...approximate)||walls.some(w=>!w)){show('Bitte innerhalb des ausgewählten Raums klicken.',true);return;}
      const known=(window.espSnapshot?.devices||[]).map(d=>d.name).filter(id=>!plan.devices.some(d=>d.id===id));
      const id=prompt('MQTT-Gerätename (Topic unter localization/):'+(known.length?'\nVerfügbar: '+known.join(', '):''),known[0]||'');if(id===null)return;
      if(!id.trim()||/[\/# +\u0000]/.test(id)||plan.devices.some(d=>d.id===id)||new TextEncoder().encode(id).length>128){show('Ungültiger oder bereits platzierter MQTT-Gerätename.',true);return;}
      const name=prompt('Anzeigename für diesen ESP:',id);if(name===null)return;
      if(!name.trim()||name.length>80){show('Bitte einen Anzeigenamen mit höchstens 80 Zeichen eingeben.',true);return;}
      const values=[];
      for(let i=0;i<2;i++){
        const direction=i===0?(walls[i].coordinate<approximate[i]?'links':'rechts'):(walls[i].coordinate<approximate[i]?'oben':'unten');
        const value=prompt(`Abstand zur nächsten Wand ${direction} in cm:`,String(Math.round(walls[i].distance*100)));if(value===null)return;
        values.push(Number(value.trim().replace(',', '.')));
      }
      try { const placement=deviceFromDistances(points,approximate,values);plan.devices.push({id,name:name.trim(),room:selected,...placement});placing=false;selectedDevice=id;dirty=true;render();show('ESP platziert. Zum Übernehmen speichern.'); }
      catch(error){show(error.message,true);} return;
    }
    if(!draft.length){
      draft.push([Number(pos.x.toFixed(6)),Number(pos.y.toFixed(6))]);
      render();show('Für die erste Wand in die gewünschte Richtung klicken.');return;
    }
    if (e.target.getAttribute('data-start') === 'true') {
      if (!canCloseRoom(draft)) { show('Der Raum lässt sich noch nicht rechtwinklig zur ersten Ecke schließen.',true); return; }
      const name=prompt('Name des Raums:');
      if(name===null)return;
      if(!name.trim()||name.length>80){show('Bitte einen Namen mit höchstens 80 Zeichen eingeben.',true);return;}
      plan.rooms.push({name:name.trim(),points:draft});selected=plan.rooms.length-1;draft=null;dirty=true;render();show('Raum angelegt. Zum Übernehmen speichern.');return;
    }
    if(draft.length>=40){show('Höchstens 40 Ecken pro Raum.',true);return;}
    try {
      const input=prompt('Länge der Wand in cm:');
      if(input===null)return;
      const value=Number(input.trim().replace(',', '.'));
      draft.push(nextWallPoint(draft,pos.x,pos.y,value));render();
      show('Für die nächste Wand in ihre Richtung klicken oder die erste Ecke zum Schließen anklicken.');
    } catch(error) { show(error.message,true); }
  });
  root.querySelector('#fp-save').onclick=async()=>{if(draft!==null){show('Bitte erst den Raum fertig zeichnen oder verwerfen.',true);return;}try{const res=await fetch('/api/floorplan',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.token},body:JSON.stringify({revision,plan})});if(!res.ok)throw new Error(await res.text());revision=(await res.json()).revision;dirty=false;placing=false;setEditing(false);selected=-1;selectedDevice=null;publishAliases();render();show('Grundriss gespeichert.');}catch(e){show(e.message,true);}};
  load().catch(e=>{root.querySelector('#fp-edit').disabled=true;show(e.message,true);});
})();
