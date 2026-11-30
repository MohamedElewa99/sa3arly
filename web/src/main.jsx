import React from 'react';
import { createRoot } from 'react-dom/client';
import Component from './App.jsx';
import { bindApp, loadCatalog, loadMarket } from './data.js';
import { bindAuth, initAuth, startTracking, adminReport } from './auth.js';
import { startScrollFx } from './scrollfx.js';
import { logoFor } from './brands.js';
import { issuesFor } from './issues.js';
import './app.css';
import './shell.css';

// first theme: what the user picked before, else the phone's dark / light mode
let saved = null;
try { saved = localStorage.getItem('sa3.theme'); } catch (e) { /* private mode */ }
const systemDark = window.matchMedia('(prefers-color-scheme: dark)');
const night = saved ? saved === 'dark' : systemDark.matches;
// page and browser-bar colour follow the app's theme (shows under the iPhone status bar)
const paint = (dark) => {
  const bg = dark ? '#000000' : '#F5F6F7';
  document.documentElement.style.background = bg;
  document.body.style.background = bg;
  document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute('content', bg));
};
paint(night);
Component.saveTheme = (dark) => {
  try { localStorage.setItem('sa3.theme', dark ? 'dark' : 'light'); } catch (e) { /* private mode */ }
  paint(dark);
};
// the phone switches dark mode -> the app switches right away (and forgets an older manual pick)
const onSystem = (e) => {
  try { localStorage.removeItem('sa3.theme'); } catch (err) { /* private mode */ }
  paint(e.matches);
  if (appRef) appRef.setState({ dark: e.matches });
};
if (systemDark.addEventListener) systemDark.addEventListener('change', onSystem); else systemDark.addListener(onSystem);

// Motion: sheets open with their own CSS entrance (transform only, no page snapshot), which stays smooth on phones.
// View Transitions were tried for open/close and made every menu wait for a full-page snapshot: removed.
const calm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
// Numbers marked data-up count up from zero when they first appear (the text node itself is changed, so React keeps it)
if (!calm && 'MutationObserver' in window) {
  const run = (el) => {
    if (el._up) return;
    el._up = true;
    const node = el.firstChild;
    if (!node || node.nodeType !== 3) return;
    const text = node.nodeValue, m = text.match(/\d[\d,]*/);
    if (!m) return;
    const end = parseInt(m[0].replace(/,/g, ''), 10);
    if (!end || end < 10) return;
    const pre = text.slice(0, m.index), post = text.slice(m.index + m[0].length), t0 = performance.now(), dur = 550;
    let mine = null;
    const step = (now) => {
      if (mine !== null && node.nodeValue !== mine) return;              // React changed it meanwhile: leave it alone
      const p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      mine = p < 1 ? pre + Math.round(end * e).toLocaleString('en-US') + post : text;
      node.nodeValue = mine;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
  new MutationObserver((list) => {
    for (const r of list) for (const n of r.addedNodes) {
      if (n.nodeType !== 1) continue;
      if (n.hasAttribute && n.hasAttribute('data-up')) run(n);
      if (n.querySelectorAll) n.querySelectorAll('[data-up]').forEach(run);
    }
  }).observe(document.body, { childList: true, subtree: true });
}

// a short confetti burst (selling a car): ~36 pieces, transform/opacity only, removed when done
Component.confetti = () => {
  if (calm || !document.body.animate) return;
  const cols = ['#3FB57A', '#E6A23C', '#4C8DFF', '#E5484D', '#F5F6F7'], box = document.createElement('div');
  box.setAttribute('aria-hidden', 'true');
  box.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:60;overflow:hidden';
  document.body.appendChild(box);
  const W = innerWidth, H = innerHeight;
  for (let i = 0; i < 36; i++) {
    const p = document.createElement('i'), w = 6 + Math.random() * 5;
    p.style.cssText = `position:absolute;left:${W / 2}px;top:${H * 0.42}px;width:${w}px;height:${w * 1.6}px;border-radius:2px;background:${cols[i % cols.length]}`;
    box.appendChild(p);
    const a = Math.random() * Math.PI * 2, r = 120 + Math.random() * 160, dx = Math.cos(a) * r, dy = Math.sin(a) * r - 140;
    p.animate([
      { transform: 'translate(-50%,-50%) rotate(0) scale(.4)', opacity: 1 },
      { transform: `translate(${dx}px,${dy}px) rotate(${Math.random() * 540}deg) scale(1)`, opacity: 1, offset: 0.45 },
      { transform: `translate(${dx * 1.15}px,${dy + 360}px) rotate(${Math.random() * 900}deg) scale(.9)`, opacity: 0 },
    ], { duration: 1300 + Math.random() * 500, easing: 'cubic-bezier(.2,.7,.4,1)', fill: 'forwards' });
  }
  setTimeout(() => box.remove(), 2000);
};

function Root() {
  return <Component night={night} ref={(r) => { if (r) { appRef = r; bindApp(r); bindAuth(r); } }} />;
}

// wide screens get the website layout (top nav + the app beside a data panel); phones get the app
const wide = window.matchMedia('(min-width: 768px)');
Component.desk = wide.matches;
Component.logoFor = logoFor;
Component.issuesFor = issuesFor;
let appRef = null;
const onWide = () => { Component.desk = wide.matches; if (appRef) appRef.forceUpdate(); };
if (wide.addEventListener) wide.addEventListener('change', onWide); else wide.addListener(onWide);

// phone browser (not the installed app): offer to install; the installed app never shows this
const HIDE = 'sa3.installHide';
let deferred = null;
const standalone = () => window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) && !window.MSStream;
Component.install = {
  ios,
  show() {
    if (standalone()) return false;
    try { if (Date.now() < +(localStorage.getItem(HIDE) || 0)) return false; } catch (e) { /* private mode */ }
    return ios || !!deferred;
  },
  prompt() {
    if (!deferred) return Promise.resolve(false);
    const d = deferred; deferred = null;
    d.prompt();
    return d.userChoice.then((c) => c.outcome === 'accepted').finally(() => { if (appRef) appRef.forceUpdate(); });
  },
  dismiss() { try { localStorage.setItem(HIDE, String(Date.now() + 14 * 864e5)); } catch (e) { /* private mode */ } },
};
window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); deferred = e; if (appRef) appRef.forceUpdate(); });
window.addEventListener('appinstalled', () => { deferred = null; if (appRef) appRef.forceUpdate(); });

createRoot(document.getElementById('root')).render(<Root />);
startScrollFx();
// keep the splash up until the first real data is in (no jumping content)
const started = Date.now();
startTracking();
Component.adminReport = adminReport;
const firstData = Promise.allSettled([loadCatalog(), loadMarket(), initAuth()]);
const hideSplash = () => {
  const el = document.getElementById('splash');
  if (!el || el.classList.contains('out')) return;
  el.classList.add('out');
  setTimeout(() => el.remove(), 600);
};
// the first visit watches the word being written (1.6s); after that the app opens in about half a second
let seen = false;
try { seen = !!localStorage.getItem('sa3.seen'); localStorage.setItem('sa3.seen', '1'); } catch (e) { /* private mode */ }
// the intro (first open of a visit) runs 3.9 s; "تخطي" ends it as soon as the data is in
const intro = document.documentElement.getAttribute('data-intro') === 'on';
const least = intro ? 3900 : seen ? 500 : 1600;
let skipped = false;
window.addEventListener('sa3-skip', () => { skipped = true; firstData.then(hideSplash); });
Promise.race([firstData, new Promise((r) => setTimeout(r, seen ? 1200 : 4000))])
  .then(() => setTimeout(() => { if (!skipped) hideSplash(); }, Math.max(0, least - (Date.now() - started))));

if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => {}); });
}
