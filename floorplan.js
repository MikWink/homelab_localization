(() => {
  'use strict';
  const root = document.getElementById('floorplan');
  const ns = 'http://www.w3.org/2000/svg';
  root.innerHTML = `<style>
  .fp-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin-top:14px}.fp-toolbar button{margin:0}.fp-toolbar input{width:100px}.fp-toolbar label{margin:0}.fp-secondary{background:#26354e;color:#e9eeff}.fp-danger{background:#633342;color:white}.fp-canvas{display:block;width:100%;height:auto;max-height:460px;touch-action:manipulation;background:#0b1422;border:1px solid #2c3a50;border-radius:12px;margin-top:14px}.fp-canvas.edit{cursor:crosshair}.fp-message{min-height:1.5em;color:#a6b4cc}.fp-room{cursor:pointer}.fp-room:hover{fill:#536b9d}.fp-selected{stroke:#aab7ff!important;stroke-width:.12!important}.fp-list{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}.fp-list button{margin:0}.fp-error{color:#ff9eaa}.fp-hint{color:#9cabc4;font-size:13px}</style>
  <div class="fp-toolbar"><button id="fp-edit" type="button">⚙ Grundriss bearbeiten</button><span id="fp-state" class="badge">Ansicht</span></div>
  <svg class="fp-canvas" viewBox="0 0 20 15" role="img" aria-label="Grundriss, 20 mal 15 Meter"></svg>
  <p class="fp-hint">Zeichenfläche: 20 × 15 Meter. Räume durch waagerechte und senkrechte Wände einzeichnen.</p>
  <div id="fp-controls" hidden><div class="fp-toolbar"><label>Raster (Meter)<input id="fp-grid" type="number" min="0.1" max="5" step="0.1"></label><button class="fp-secondary" id="fp-new" type="button">+ Raum zeichnen</button><button class="fp-secondary" id="fp-undo" type="button">Letzte Ecke zurück</button><button class="fp-danger" id="fp-delete" type="button">Raum löschen</button><button id="fp-save" type="button">Änderungen speichern</button><button class="fp-secondary" id="fp-cancel" type="button">Verwerfen</button></div><div class="fp-list" id="fp-list"></div></div><p class="fp-message" aria-live="polite"></p>`;
  const svg = root.querySelector('svg'), controls = root.querySelector('#fp-controls');
  const state = root.querySelector('#fp-state'), message = root.querySelector('.fp-message');
  const grid = root.querySelector('#fp-grid'), list = root.querySelector('#fp-list');
  let plan, revision, editing = false, selected = -1, draft = null, dirty = false;
  const show = (text, error = false) => { message.textContent = text; message.classList.toggle('fp-error', error); };
  function element(tag, attrs) { const el = document.createElementNS(ns, tag); for (const [k,v] of Object.entries(attrs)) el.setAttribute(k, v); return el; }
  function render() {
    svg.replaceChildren();
    const step = Number(grid.value) || plan.grid;
    for (let x=0; x<=20.00001; x+=step) svg.append(element('line',{x1:x,y1:0,x2:x,y2:15,stroke:'#25344b','stroke-width':'.015'}));
    for (let y=0; y<=15.00001; y+=step) svg.append(element('line',{x1:0,y1:y,x2:20,y2:y,stroke:'#25344b','stroke-width':'.015'}));
    plan.rooms.forEach((room, index) => {
      const polygon = element('polygon',{points:room.points.map(p=>p.join(',')).join(' '),fill:'#283c60',stroke:'#8298d3','stroke-width':'.07',class:'fp-room'+(selected===index?' fp-selected':'')});
      polygon.addEventListener('click', e=>{ if(editing && draft===null){e.stopPropagation();selected=index;render();show('Raum ausgewählt: '+room.name);} }); svg.append(polygon);
      const p=room.points[0], label=element('text',{x:p[0]+.15,y:p[1]+.35,fill:'#e1eaff','font-size':'.32','pointer-events':'none'}); label.textContent=room.name; svg.append(label);
    });
    if (draft && draft.length) {
      svg.append(element('polyline',{points:draft.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#63e6c0','stroke-width':'.09'}));
      draft.forEach((p,i)=>svg.append(element('circle',{cx:p[0],cy:p[1],r:i===0?'.16':'.1',fill:i===0?'#63e6c0':'#fff'})));
    }
    list.replaceChildren();
    plan.rooms.forEach((room,i)=>{const b=document.createElement('button');b.type='button';b.className='fp-secondary';b.textContent=room.name;b.addEventListener('click',()=>{selected=i;draft=null;render();show('Raum ausgewählt: '+room.name);});list.append(b);});
  }
  async function load() {
    const res=await fetch('/api/floorplan'); if(!res.ok) throw new Error('Grundriss konnte nicht geladen werden.');
    const data=await res.json();plan=data.plan;revision=data.revision;grid.value=plan.grid;selected=-1;draft=null;dirty=false;render();
  }
  root.querySelector('#fp-edit').onclick=()=>{editing=true;controls.hidden=false;svg.classList.add('edit');state.textContent='Bearbeiten';show('„Raum zeichnen“ wählen. Klicke zum Abschluss erneut auf die erste Ecke.');};
  root.querySelector('#fp-new').onclick=()=>{selected=-1;draft=[];render();show('Erste Ecke auf dem Raster auswählen.');};
  root.querySelector('#fp-undo').onclick=()=>{if(draft && draft.length){draft.pop();render();}};
  root.querySelector('#fp-delete').onclick=()=>{if(selected<0){show('Wähle zuerst einen Raum.',true);return;} if(confirm('Raum „'+plan.rooms[selected].name+'“ aus dem Entwurf löschen?')){plan.rooms.splice(selected,1);selected=-1;dirty=true;render();show('Raum im Entwurf gelöscht. Zum Übernehmen speichern.');}};
  root.querySelector('#fp-cancel').onclick=async()=>{if((dirty || (draft && draft.length))&&!confirm('Ungespeicherte Änderungen verwerfen?'))return;try{await load();editing=false;controls.hidden=true;svg.classList.remove('edit');state.textContent='Ansicht';show('');}catch(e){show(e.message,true);}};
  grid.addEventListener('change',()=>{const value=Number(grid.value);if(!Number.isFinite(value)||value<.1||value>5){grid.value=plan.grid;show('Rasterweite muss zwischen 0,1 und 5 Metern liegen.',true);return;}plan.grid=value;dirty=true;render();show('Raster geändert; bestehende Raummaße bleiben unverändert.');});
  svg.addEventListener('click', e=>{
    if(!editing||draft===null)return;
    const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;const pos=p.matrixTransform(svg.getScreenCTM().inverse());const step=plan.grid;
    const x=Number((Math.round(pos.x/step)*step).toFixed(6)), y=Number((Math.round(pos.y/step)*step).toFixed(6));
    if(x<0||y<0||x>20||y>15)return;
    if(draft.length>=4 && x===draft[0][0] && y===draft[0][1]){
      const last=draft[draft.length-1];if(last[0]!==x && last[1]!==y){show('Die letzte Wand muss waagerecht oder senkrecht sein.',true);return;}
      const name=prompt('Name des Raums:');if(name===null)return;if(!name.trim()||name.length>80){show('Bitte einen Namen mit höchstens 80 Zeichen eingeben.',true);return;}
      plan.rooms.push({name:name.trim(),points:draft});selected=plan.rooms.length-1;draft=null;dirty=true;render();show('Raum angelegt. Zum Übernehmen speichern.');return;
    }
    if(draft.length){const last=draft[draft.length-1];if((last[0]===x)===(last[1]===y)){show('Jede Wand muss waagerecht oder senkrecht und länger als null sein.',true);return;}}
    if(draft.length>=40){show('Höchstens 40 Ecken pro Raum.',true);return;}draft.push([x,y]);render();show('Nächste Ecke wählen; zum Schließen erste Ecke anklicken.');
  });
  root.querySelector('#fp-save').onclick=async()=>{if(draft!==null){show('Bitte erst den Raum fertig zeichnen oder verwerfen.',true);return;}try{const res=await fetch('/api/floorplan',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.token},body:JSON.stringify({revision,plan})});if(!res.ok)throw new Error(await res.text());revision=(await res.json()).revision;dirty=false;editing=false;controls.hidden=true;svg.classList.remove('edit');state.textContent='Ansicht';selected=-1;render();show('Grundriss gespeichert.');}catch(e){show(e.message,true);}};
  load().catch(e=>{root.querySelector('#fp-edit').disabled=true;show(e.message,true);});
})();
