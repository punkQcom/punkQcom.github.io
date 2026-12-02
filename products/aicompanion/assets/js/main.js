/* AI Companion site: theme, language (FI/EN), navigation, scroll reveal. */
'use strict';

const THEME_KEY = 'punkq-theme';
const LANG_KEY = 'aicompanion-lang';
window.AIC = { lang: 'fi' };

function setTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  try { localStorage.setItem(THEME_KEY, theme); } catch (_) {}
}

/* Finnish is the text in the page; English lives in data-en on the same element. */
function applyLang(lang) {
  window.AIC.lang = lang;
  document.documentElement.setAttribute('lang', lang);
  document.querySelectorAll('[data-en]').forEach(el => {
    const isMeta = el.tagName === 'META';
    if (el.dataset.fi === undefined) {
      el.dataset.fi = isMeta ? el.getAttribute('content') : el.innerHTML;
    }
    const text = lang === 'en' ? el.dataset.en : el.dataset.fi;
    if (isMeta) el.setAttribute('content', text); else el.innerHTML = text;
  });
  document.querySelectorAll('.lang-select').forEach(sel => { sel.value = lang; });
  try { localStorage.setItem(LANG_KEY, lang); } catch (_) {}
  document.dispatchEvent(new CustomEvent('aic:lang', { detail: lang }));
}

function initialLang() {
  const fromUrl = new URLSearchParams(location.search).get('lang');
  if (fromUrl === 'fi' || fromUrl === 'en') return fromUrl;
  try {
    const stored = localStorage.getItem(LANG_KEY);
    if (stored === 'fi' || stored === 'en') return stored;
  } catch (_) {}
  return 'fi';
}

function initNav() {
  const nav = document.getElementById('nav');
  const burger = document.getElementById('nav-burger');
  const links = document.getElementById('nav-links');
  const onScroll = () => nav && nav.classList.toggle('scrolled', window.scrollY > 8);
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  if (burger && links) {
    burger.addEventListener('click', () => {
      const open = links.classList.toggle('open');
      burger.setAttribute('aria-expanded', String(open));
    });
    links.querySelectorAll('a').forEach(a => a.addEventListener('click', () => {
      links.classList.remove('open');
      burger.setAttribute('aria-expanded', 'false');
    }));
  }

  const toggle = document.getElementById('theme-toggle');
  if (toggle) {
    toggle.addEventListener('click', () => {
      const dark = document.documentElement.getAttribute('data-theme') === 'dark';
      setTheme(dark ? 'light' : 'dark');
    });
  }
  document.querySelectorAll('.lang-select').forEach(sel => {
    sel.addEventListener('change', () => applyLang(sel.value));
  });
}

function initReveal() {
  const els = document.querySelectorAll('.reveal');
  if (!('IntersectionObserver' in window)) {
    els.forEach(el => el.classList.add('visible'));
    return;
  }
  const io = new IntersectionObserver(entries => {
    entries.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('visible'); io.unobserve(e.target); }
    });
  }, { threshold: 0.1, rootMargin: '0px 0px -30px 0px' });
  els.forEach(el => io.observe(el));
}

/* Any clock on a drawn device shows the visitor's own time. */
function initClocks() {
  const tick = () => {
    const now = new Date();
    const hm = String(now.getHours()).padStart(2, '0') + ':' + String(now.getMinutes()).padStart(2, '0');
    document.querySelectorAll('[data-clock]').forEach(el => { el.textContent = hm; });
    const fi = ['su', 'ma', 'ti', 'ke', 'to', 'pe', 'la'];
    const en = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    const day = (window.AIC.lang === 'en' ? en : fi)[now.getDay()];
    const date = day + ' ' + now.getDate() + '.' + (now.getMonth() + 1) + '.';
    document.querySelectorAll('[data-date]').forEach(el => { el.textContent = date; });
  };
  tick();
  setInterval(tick, 5000);
  document.addEventListener('aic:lang', tick);
}

document.addEventListener('DOMContentLoaded', () => {
  initNav();
  applyLang(initialLang());
  initReveal();
  initClocks();
});
