// Android-only controls. Stored plans never leave the device unless opened or shared.
const key = 'weather-route.trips.v1';
const readTrips = () => JSON.parse(localStorage.getItem(key) || '[]');
const css = document.createElement('style');
css.textContent = `
  #trips {display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
  #trips button, #saved button {color:#b7d5e0;border:1px solid #294055;font-size:14px;min-height:44px;padding:8px 12px}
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
  localStorage.setItem("weather-route.lang", data.lang);
  const t = (bg,en) => data.lang === 'en' ? en : bg;
  const root = document.querySelector('#weather');
  const bar = document.createElement('div');
  bar.id = 'trips';
  root.querySelector('form').after(bar);
  const list = document.createElement('dialog');
  list.id = 'saved';
  root.append(list);
  const title = t('Запазени','Saved');
  const saved = button(title, () => {
    list.replaceChildren(button(t('Затвори','Close'), () => list.close()));
    const items = readTrips();
    if (!items.length) list.append(document.createTextNode(t('Няма запазени маршрути.','No saved trips.')));
    for (const trip of items) {
      const row = document.createElement('div');
      const name = trip.city ? trip.origin : [trip.origin, trip.via1, trip.via2, trip.destination].filter(Boolean).join(' → ');
      row.append(button(name, () => {
        list.close();
        open({...trip, lang:data.lang, depart:0});
      }),button(t('Премахни','Remove'),()=>{
        items.splice(items.indexOf(trip),1);
        localStorage.setItem(key,JSON.stringify(items));
        row.remove();
        if (!items.length) list.close();
      }));
      list.append(row);
    }
    list.showModal();
  });
  bar.append(saved);
  if (!data.error) {
    const trip = {city:data.city,alt:data.alt || 0};
    for (const name of data.city ? ['origin'] : ['origin','via1','via2','destination']) {
      trip[name] = data[name] || '';
      trip[name+'Choice'] = data[name+'Choice'] || '';
    }
    const save = button(t('Запази','Save'),()=>{
      const items=readTrips().filter(x=>JSON.stringify(x)!==JSON.stringify(trip));
      localStorage.setItem(key,JSON.stringify([trip,...items]));
      save.textContent=t('Запазено','Saved ✓');
    });
    bar.append(save);
  }
  bar.append(button(t('Обнови','Refresh'),()=>open({...data,refresh:true})));
  bar.append(button(t('Нова версия?','Check for updates'),()=>{window.location.href='/check-update?lang='+encodeURIComponent(data.lang==='bg'?'bg':'en')}));
  const link=document.createElement('a');
  link.href='/privacy.html';
  link.textContent=t('Поверителност','Privacy');
  root.querySelector('footer').append(' · ',link);
});
