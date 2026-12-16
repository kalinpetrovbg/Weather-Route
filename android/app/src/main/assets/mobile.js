// Android-only controls. Stored plans never leave the device unless opened or shared.
const key = 'weather-route.trips.v1';
const readTrips = () => JSON.parse(localStorage.getItem(key) || '[]');
const css = document.createElement('style');
css.textContent = `
   #saved button {color:#b7d5e0;border:1px solid #294055;font-size:14px;min-height:44px;padding:8px 12px}
  #saved {width:92%;background:#101a29;color:white;border:1px solid #31445a;border-radius:20px}
  #saved::backdrop {background:#030911ce}
  #saved>div {display:flex;gap:8px;margin:12px 0}
  #saved>div button:first-child {flex:1}
  #saved>div button:last-child {color:#ffb198}
  #weather .stop {min-width:105px}
  #weather .field input, #weather .field select {font-size:16px}
  #weather .field input {min-height:32px}
  #weather .date {display:none}
  #scene {touch-action:pan-y}
`;
document.head.append(css);

function button(label, action) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = label;
  b.onclick = action;
  return b;
}

window.addEventListener('weather-render', ({detail: {data, open}}) => {
  const t = (_,en) => en;
  const root = document.querySelector('#weather');
  const panel = root.querySelector('#settings-panel');
  const routeActions = root.querySelector('.route-actions');
  const toggle = root.querySelector('#settings-toggle');
  const closeSettings = () => { panel.hidden = true; toggle.setAttribute('aria-expanded','false'); };
  const list = document.createElement('dialog');
  list.id = 'saved';
  root.append(list);
  let syncSave = () => {};
  const title = t('Любими','Favorites');
  const saved = button(title, () => {
    closeSettings();
    list.replaceChildren(button(t('Затвори','Close'), () => list.close()));
    const items = readTrips();
    if (!items.length) list.append(document.createTextNode(t('Няма запазени маршрути или градове.','No saved routes or cities.')));
    for (const trip of items) {
      const row = document.createElement('div');
      const name = trip.city ? trip.origin : [trip.origin, trip.via1, trip.via2, trip.destination].filter(Boolean).join(' → ');
      row.append(button(name, () => {
        list.close();
        open({...trip, lang:'en', depart:0});
      }),button(t('Премахни','Remove'),()=>{
        items.splice(items.indexOf(trip),1);
        localStorage.setItem(key,JSON.stringify(items));
        row.remove();
        syncSave();
        if (!items.length) list.close();
      }));
      list.append(row);
    }
    list.showModal();
  });
  panel.append(saved);
  if (!data.error && data.rows?.length) {
    const trip = {city:data.city,alt:data.alt || 0};
    for (const name of data.city ? ['origin'] : ['origin','via1','via2','destination']) {
      trip[name] = data[name] || '';
      trip[name+'Choice'] = data[name+'Choice'] || '';
    }
    const sameTrip = x => JSON.stringify(x) === JSON.stringify(trip);
    const save = button('',()=>{
      const items=readTrips();
      if (!items.some(sameTrip)) localStorage.setItem(key,JSON.stringify([trip,...items]));
      syncSave();
    });
    save.id = 'save-trip';
    save.innerHTML = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l4 4L19 6"/></svg>';
    syncSave = () => {
      const exists=readTrips().some(sameTrip);
      const label=exists?'Saved':'Save';
      save.title=label;
      save.setAttribute('aria-label',label);
      save.setAttribute('aria-pressed',String(exists));
    };
    syncSave();
    routeActions.append(save);
  }
  panel.append(button(t('Обнови','Refresh'),()=>{closeSettings();open({...data,refresh:true});}));
  const update=button(t('Версии','Updates'),()=>{window.location.href='/check-update'});
  update.setAttribute('aria-label',t('Провери за обновяване','Check for updates'));
  panel.append(update);
  const link=document.createElement('a');
  link.href='/privacy.html';
  link.textContent=t('Поверителност','Privacy');
  root.querySelector('footer').append(' · ',link);
});
