/* AI Companion demo: a browser illustration of the device's views.
   Everything here is scripted and local. Nothing is sent anywhere. */
'use strict';

(function () {
  const $ = id => document.getElementById(id);
  const lang = () => (window.AIC && window.AIC.lang) || 'fi';
  const t = (fi, en) => (lang() === 'en' ? en : fi);
  const icon = (name, cls) =>
    '<svg class="icon' + (cls ? ' ' + cls : '') + '" aria-hidden="true"><use href="assets/img/icons.svg#' + name + '"/></svg>';

  /* ---------- Views ---------- */
  const PAGES = [
    { id: 'calendar', icon: 'calendar', fi: 'Kalenteri', en: 'Calendar' },
    { id: 'radio', icon: 'radio', fi: 'Radio', en: 'Radio' },
    { id: 'alarms', icon: 'bell', fi: 'Herätykset', en: 'Alarms' },
    { id: 'home', icon: 'home', fi: 'Koti', en: 'Home' },
    { id: 'settings', icon: 'sliders', fi: 'Asetukset', en: 'Settings' },
    { id: 'sleep', icon: 'moon', fi: 'Lepotila', en: 'Sleep' },
    { id: 'about', icon: 'info', fi: 'Tietoja', en: 'About' },
  ];
  let page = 3; /* Home */

  function go(i) {
    page = Math.max(0, Math.min(PAGES.length - 1, i));
    $('track').style.transform = 'translateX(' + (-100 * page) + '%)';
    /* Off-screen views must not take focus, or the browser scrolls the screen sideways. */
    [...$('track').children].forEach((el, n) => { el.inert = n !== page; });
    [...$('dots').children].forEach((d, n) => d.classList.toggle('on', n === page));
    [...$('tabs').children].forEach((b, n) => {
      b.classList.toggle('on', n === page);
      b.setAttribute('aria-selected', String(n === page));
    });
  }
  const goTo = id => go(PAGES.findIndex(p => p.id === id));

  function renderTabs() {
    $('dots').innerHTML = PAGES.map(() => '<i></i>').join('');
    $('tabs').innerHTML = PAGES.map((p, n) =>
      '<button class="demo-tab" type="button" role="tab" data-n="' + n + '">' + icon(p.icon) + t(p.fi, p.en) + '</button>').join('');
    go(page);
  }

  /* ---------- Calendar ---------- */
  const MONTHS_FI = ['tammi', 'helmi', 'maalis', 'huhti', 'touko', 'kesä', 'heinä', 'elo', 'syys', 'loka', 'marras', 'joulu'];
  const MONTHS_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const DOW_FI = ['ma', 'ti', 'ke', 'to', 'pe', 'la', 'su'];
  const DOW_EN = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const today = new Date();
  const dayOffset = n => new Date(today.getFullYear(), today.getMonth(), today.getDate() + n);
  const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  const events = [
    { date: dayOffset(1), time: '10.00', fi: 'Hammaslääkäri', en: 'Dentist' },
    { date: dayOffset(3), time: '14.00', fi: 'Kahvit naapurin kanssa', en: 'Coffee with the neighbour' },
  ];

  function isoWeek(d) {
    const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
    const day = x.getUTCDay() || 7;
    x.setUTCDate(x.getUTCDate() + 4 - day);
    const yearStart = new Date(Date.UTC(x.getUTCFullYear(), 0, 1));
    return Math.ceil(((x - yearStart) / 86400000 + 1) / 7);
  }

  function renderCalendar() {
    const y = today.getFullYear(), m = today.getMonth();
    $('cal-month').textContent = String(m + 1).padStart(2, '0') + '/' + y;
    const first = new Date(y, m, 1);
    const start = new Date(y, m, 1 - ((first.getDay() + 6) % 7));
    let html = '<span></span>' + (lang() === 'en' ? DOW_EN : DOW_FI).map(d => '<span class="dow">' + d + '</span>').join('');
    for (let w = 0; w < 6; w++) {
      const monday = new Date(start.getFullYear(), start.getMonth(), start.getDate() + w * 7);
      if (w >= 4 && monday.getMonth() !== m) break;
      html += '<span class="wk">' + isoWeek(monday) + '</span>';
      for (let d = 0; d < 7; d++) {
        const cur = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + d);
        const cls = [
          cur.getMonth() !== m ? 'out' : '',
          sameDay(cur, today) ? 'today' : '',
          events.some(e => sameDay(e.date, cur)) ? 'ev' : '',
        ].filter(Boolean).join(' ');
        html += '<span class="' + cls + '">' + cur.getDate() + '</span>';
      }
    }
    $('cal-grid').innerHTML = html;

    const months = lang() === 'en' ? MONTHS_EN : MONTHS_FI;
    const dows = lang() === 'en' ? DOW_EN : DOW_FI;
    $('agenda').innerHTML = events.slice().sort((a, b) => a.date - b.date).map(e =>
      '<div class="agenda-item"><b>' + e.time + '</b><span>' + t(e.fi, e.en) +
      '<small>' + dows[(e.date.getDay() + 6) % 7] + ' ' + e.date.getDate() + '. ' + months[e.date.getMonth()] + '</small></span></div>').join('');
  }

  /* ---------- Alarms ---------- */
  const alarms = [{ time: '07:30', fi: 'Herätys', en: 'Wake up', repFi: 'Ma-Pe', repEn: 'Mon-Fri' }];
  let newAlarm = -1;

  function renderAlarms() {
    let html = '';
    for (let i = 0; i < 4; i++) {
      const a = alarms[i];
      html += a
        ? '<div class="tile' + (i === newAlarm ? ' new' : '') + '"><b>' + a.time + '</b><span>' + t(a.fi, a.en) + '</span><small>' + t(a.repFi, a.repEn) + '</small></div>'
        : '<div class="tile empty">' + t('(tyhjä)', '(empty)') + '</div>';
    }
    $('tiles').innerHTML = html;
  }

  /* ---------- Radio ---------- */
  const stations = [
    { name: 'Radio SUN', fav: true },
    { fi: 'Iskelmäkanava', en: 'Finnish hits', fav: true },
    { fi: 'Klassinen musiikki', en: 'Classical music', fav: false },
    { fi: 'Uutiset', en: 'News', fav: false },
  ];
  let playing = -1;

  function renderRadio() {
    $('radio').innerHTML = stations.map((s, n) =>
      '<button class="station' + (n === playing ? ' playing' : '') + '" type="button" data-n="' + n + '">' +
      icon(n === playing ? 'pause' : 'play') + '<span class="st-name">' + (s.name || t(s.fi, s.en)) + '</span>' +
      '<span class="st-now">' + t('Soi nyt', 'Now playing') + '</span>' +
      icon('star', 'fav' + (s.fav ? ' solid' : '')) + '</button>').join('');
  }

  /* ---------- Example conversations ---------- */
  const TALKS = [
    {
      chipFi: 'Muistutus', chipEn: 'Reminder', icon: 'bell',
      youFi: 'Muistuta minua lääkkeistä joka aamu kahdeksalta.',
      youEn: 'Remind me to take my medicine every morning at eight.',
      aiFi: 'Selvä. Muistutan sinua lääkkeistä joka aamu kello kahdeksan.',
      aiEn: 'Of course. I will remind you about your medicine every morning at eight.',
      after() {
        if (!alarms.some(a => a.time === '08:00')) {
          alarms.push({ time: '08:00', fi: 'Lääkkeet', en: 'Medicine', repFi: 'Joka päivä', repEn: 'Every day' });
        }
        newAlarm = alarms.findIndex(a => a.time === '08:00');
        renderAlarms();
        goTo('alarms');
      },
    },
    {
      chipFi: 'Radio', chipEn: 'Radio', icon: 'radio',
      youFi: 'Soita Radio SUN.',
      youEn: 'Play Radio SUN.',
      aiFi: 'Soitetaan Radio SUN.',
      aiEn: 'Playing Radio SUN.',
      after() { playing = 0; renderRadio(); goTo('radio'); },
    },
    {
      chipFi: 'Kalenteri', chipEn: 'Calendar', icon: 'calendar',
      youFi: 'Minulla on kampaaja ylihuomenna kello kaksitoista.',
      youEn: 'I have the hairdresser the day after tomorrow at twelve.',
      aiFi: 'Lisäsin kalenteriin: kampaaja ylihuomenna kello 12.',
      aiEn: 'Added to the calendar: hairdresser the day after tomorrow at 12.',
      after() {
        if (!events.some(e => e.fi === 'Kampaaja')) {
          events.push({ date: dayOffset(2), time: '12.00', fi: 'Kampaaja', en: 'Hairdresser' });
        }
        renderCalendar();
        goTo('calendar');
      },
    },
    {
      chipFi: 'Juttuhetki', chipEn: 'A chat', icon: 'chat',
      youFi: 'Leivoin tänään pullaa pitkästä aikaa.',
      youEn: 'I baked buns today for the first time in ages.',
      aiFi: 'Sepä mukavaa! Tuliko niistä yhtä hyviä kuin ennen? Kenelle aiot tarjota niitä?',
      aiEn: 'How lovely! Did they turn out as good as before? Who are you going to share them with?',
      after() {},
    },
  ];
  let nextTalk = 0;
  let busy = false;
  let state = 'idle';

  const STATES = {
    idle: ['Napauta ja puhu', 'Tap and talk'],
    listening: ['Kuuntelen…', 'Listening…'],
    thinking: ['Hetkinen…', 'One moment…'],
    speaking: ['', ''],
  };

  function setState(s) {
    state = s;
    const scr = $('scr');
    scr.classList.remove('is-listening', 'is-thinking', 'is-speaking');
    if (s !== 'idle') scr.classList.add('is-' + s);
    $('state').textContent = t(STATES[s][0], STATES[s][1]);
  }

  const wait = ms => new Promise(r => setTimeout(r, ms));

  function bubble(who, text) {
    const el = document.createElement('div');
    el.className = 'bubble' + (who === 'ai' ? ' ai' : '');
    const label = document.createElement('small');
    label.textContent = who === 'ai' ? t('AI-kaveri', 'Companion') : t('Sinä', 'You');
    const body = document.createElement('span');
    body.textContent = text;
    el.append(label, body);
    $('log').append(el);
  }

  async function runTalk(n) {
    if (busy) return;
    busy = true;
    const talk = TALKS[n];
    nextTalk = (n + 1) % TALKS.length;
    $('log').innerHTML = '';
    goTo('home');
    await wait(350);
    setState('listening');
    await wait(500);
    bubble('you', t(talk.youFi, talk.youEn));
    await wait(1700);
    setState('thinking');
    await wait(900);
    setState('speaking');
    bubble('ai', t(talk.aiFi, talk.aiEn));
    await wait(2600);
    setState('idle');
    await wait(300);
    talk.after();
    busy = false;
  }

  function renderChips() {
    $('chips').innerHTML = TALKS.map((c, n) =>
      '<button class="btn btn-ghost btn-sm" type="button" data-n="' + n + '">' + icon(c.icon) + t(c.chipFi, c.chipEn) + '</button>').join('');
  }

  /* ---------- Settings ---------- */
  const visible = { clock: true, date: true, wifi: true, batt: true };

  function applyVisible() {
    document.querySelectorAll('#scr [data-clock]').forEach(el => { el.style.visibility = visible.clock ? '' : 'hidden'; });
    document.querySelectorAll('#scr .scr-status [data-date]').forEach(el => { el.style.visibility = visible.date ? '' : 'hidden'; });
    const grp = document.querySelectorAll('#scr .scr-status .grp')[1];
    if (grp) {
      const parts = grp.children;
      parts[0].style.display = visible.wifi ? '' : 'none';
      parts[1].style.display = visible.batt ? '' : 'none';
      parts[2].style.display = visible.batt ? '' : 'none';
    }
  }

  /* ---------- Wiring ---------- */
  function renderAll() {
    renderTabs();
    renderCalendar();
    renderAlarms();
    renderRadio();
    renderChips();
    setState(state);
    document.querySelectorAll('#dev-lang button').forEach(b => b.classList.toggle('on', b.dataset.lang === lang()));
  }

  function init() {
    /* demo.html?view=radio opens that view directly. */
    const view = new URLSearchParams(location.search).get('view');
    const wanted = PAGES.findIndex(p => p.id === view);
    if (wanted >= 0) page = wanted;
    renderAll();
    document.addEventListener('aic:lang', renderAll);

    $('prev').addEventListener('click', () => go(page - 1));
    $('next').addEventListener('click', () => go(page + 1));
    $('tabs').addEventListener('click', e => {
      const b = e.target.closest('[data-n]');
      if (b) go(Number(b.dataset.n));
    });
    $('chips').addEventListener('click', e => {
      const b = e.target.closest('[data-n]');
      if (b) runTalk(Number(b.dataset.n));
    });
    $('mic').addEventListener('click', () => runTalk(nextTalk));
    $('radio').addEventListener('click', e => {
      const b = e.target.closest('[data-n]');
      if (!b) return;
      const n = Number(b.dataset.n);
      playing = playing === n ? -1 : n;
      renderRadio();
    });

    document.addEventListener('keydown', e => {
      if (e.target.closest('select, input, textarea')) return;
      if (e.key === 'ArrowLeft') go(page - 1);
      if (e.key === 'ArrowRight') go(page + 1);
    });

    /* Swipe on the screen */
    const screen = $('screen');
    let startX = null;
    screen.addEventListener('pointerdown', e => { startX = e.clientX; });
    screen.addEventListener('pointerup', e => {
      if (startX === null) return;
      const dx = e.clientX - startX;
      startX = null;
      if (Math.abs(dx) > 40) go(page + (dx < 0 ? 1 : -1));
    });
    screen.addEventListener('pointercancel', () => { startX = null; });

    /* Switches and segmented choices */
    document.querySelectorAll('#scr .sw').forEach(sw => sw.addEventListener('click', () => {
      const on = sw.classList.toggle('on');
      if (sw.dataset.toggle) { visible[sw.dataset.toggle] = on; applyVisible(); }
    }));
    $('greet').addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b) return;
      [...$('greet').children].forEach(x => x.classList.toggle('on', x === b));
    });
    $('dev-lang').addEventListener('click', e => {
      const b = e.target.closest('[data-lang]');
      if (!b) return;
      const sel = document.querySelector('.lang-select');
      sel.value = b.dataset.lang;
      sel.dispatchEvent(new Event('change'));
    });

    const started = Date.now();
    setInterval(() => {
      const s = Math.floor((Date.now() - started) / 1000);
      const p = n => String(n).padStart(2, '0');
      $('uptime').textContent = p(Math.floor(s / 3600)) + ':' + p(Math.floor(s / 60) % 60) + ':' + p(s % 60);
    }, 1000);
  }

  document.addEventListener('DOMContentLoaded', init);
})();
