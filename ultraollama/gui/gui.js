// UltraOllama admin GUI. Plain JS, no build step, no outside requests.
//
// Safety: every string that came from the network (device and helper names, user agents, IPs,
// model names, log lines) reaches the page as text (textContent / Text nodes), never as HTML.
// The API token comes in the link's #fragment, moves to sessionStorage, and leaves the address bar.
'use strict';

(() => {
  // ----- the token --------------------------------------------------------------------------

  let token = null;
  const fromLink = /^#k=([A-Za-z0-9_-]{20,})/.exec(location.hash);
  try {
    if (fromLink) sessionStorage.setItem('uo.k', fromLink[1]);
    token = sessionStorage.getItem('uo.k');
  } catch {
    token = fromLink ? fromLink[1] : null; // storage blocked: this tab only
  }
  if (fromLink) history.replaceState(null, '', location.pathname + '#/overview');
  // `uo gui` again on an open tab: only the #fragment changes, which loads nothing by itself.
  window.addEventListener('hashchange', () => /^#k=/.test(location.hash) && location.reload());

  // ----- API --------------------------------------------------------------------------------

  class ApiError extends Error {
    constructor(message, status) {
      super(message);
      this.status = status;
    }
  }

  async function call(part, cmd, args = {}) {
    let response;
    try {
      response = await fetch('/api', {
        method: 'POST',
        cache: 'no-store',
        headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
        body: JSON.stringify({ part, cmd, args }),
      });
    } catch {
      throw new ApiError('UltraOllama is not answering', 0);
    }
    let body = null;
    try {
      body = await response.json();
    } catch {
      /* not JSON: reported below */
    }
    if (!response.ok) throw new ApiError((body && body.error) || 'HTTP ' + response.status, response.status);
    return body.result;
  }
  const hub = (cmd, args) => call('hub', cmd, args);
  const gate = (cmd, args) => call('gate', cmd, args);
  const own = (cmd, args) => call('gui', cmd, args);

  // ----- DOM helpers (text only, never HTML) --------------------------------------------------

  const $ = (sel, root = document) => root.querySelector(sel);

  function add(el, kids) {
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false || kid === '') continue;
      el.append(kid instanceof Node ? kid : String(kid));
    }
    return el;
  }

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') el.className = value;
      else if (key === 'text') el.textContent = value;
      else if (key === 'style') Object.assign(el.style, value);
      else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
      else if (key.includes('-') || !(key in el)) el.setAttribute(key, value === true ? '' : value);
      else el[key] = value;
    }
    return add(el, kids);
  }

  const NS = 'http://www.w3.org/2000/svg';
  function svg(tag, attrs, ...kids) {
    const el = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) el.setAttribute(key, value);
    return add(el, kids);
  }

  const ICONS = {
    overview: 'M3 3h7v9H3z M14 3h7v5h-7z M14 12h7v9h-7z M3 16h7v5H3z',
    server: 'M3 4h18v6H3z M3 14h18v6H3z M7 7h.01 M7 17h.01',
    box: 'M21 16V8l-9-5-9 5v8l9 5 9-5z M3.3 7.6 12 12l8.7-4.4 M12 22V12',
    phone: 'M7 2h10a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1z M12 18h.01',
    link: 'M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7 M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7',
    activity: 'M22 12h-4l-3 9L9 3l-3 9H2',
    shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z',
    sliders: 'M4 21v-7 M4 10V3 M12 21v-9 M12 8V3 M20 21v-5 M20 12V3 M1 14h6 M9 8h6 M17 16h6',
    lock: 'M5 11h14v10H5z M8 11V7a4 4 0 0 1 8 0v4',
    unlock: 'M5 11h14v10H5z M8 11V7a4 4 0 0 1 7.9-1',
    search: 'M11 19a8 8 0 1 1 0-16 8 8 0 0 1 0 16z M21 21l-4.3-4.3',
    alert: 'M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z M12 9v4 M12 17h.01',
    x: 'M18 6 6 18 M6 6l12 12',
    plus: 'M12 5v14 M5 12h14',
    copy: 'M9 9h12v12H9z M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1',
    check: 'M20 6 9 17l-5-5',
    zap: 'M13 2 3 14h9l-1 8 10-12h-9l1-8z',
    inbox: 'M22 12h-6l-2 3h-4l-2-3H2 M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z',
    chip: 'M5 5h14v14H5z M9 9h6v6H9z M9 1v4 M15 1v4 M9 19v4 M15 19v4 M19 9h4 M19 15h4 M1 9h4 M1 15h4',
    clock: 'M12 22a10 10 0 1 1 0-20 10 10 0 0 1 0 20z M12 6v6l4 2',
    pause: 'M6 4h4v16H6z M14 4h4v16h-4z',
    play: 'M6 3l14 9-14 9z',
    gauge: 'M12 14l4-4 M3.3 19a10 10 0 1 1 17.4 0',
    stop: 'M5 5h14v14H5z',
  };

  function icon(name, size = 18) {
    return svg(
      'svg',
      {
        width: size,
        height: size,
        viewBox: '0 0 24 24',
        fill: 'none',
        stroke: 'currentColor',
        'stroke-width': 2,
        'stroke-linecap': 'round',
        'stroke-linejoin': 'round',
        'aria-hidden': 'true',
      },
      svg('path', { d: ICONS[name] }),
    );
  }

  // ----- formatting ---------------------------------------------------------------------------

  const GiB = 1024 ** 3;
  const gib = (b) => (b === null || b === undefined ? '-' : (b / GiB).toFixed(1));
  function bytes(n) {
    if (n === null || n === undefined) return '-';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) {
      n /= 1024;
      i++;
    }
    return (i ? n.toFixed(1) : n) + ' ' + units[i];
  }
  function dur(s) {
    s = Math.max(0, Math.floor(s));
    const d = Math.floor(s / 86400), hr = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    if (d) return `${d}d ${hr}h`;
    if (hr) return `${hr}h ${m}m`;
    if (m) return `${m}m ${s % 60}s`;
    return `${s % 60}s`;
  }
  const now = () => Date.now() / 1000;
  const ago = (ts) => (!ts ? 'never' : now() - ts < 5 ? 'just now' : dur(now() - ts) + ' ago');
  const pad = (v) => String(v).padStart(2, '0');
  function stamp(ts) {
    if (!ts) return '-';
    const d = new Date(ts * 1000);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  const clock = (ts) => stamp(ts).slice(11);
  const mmss = (s) => `${Math.floor(Math.max(0, s) / 60)}:${pad(Math.floor(Math.max(0, s) % 60))}`;
  const num = (v) => (v === null || v === undefined ? '-' : Number(v).toLocaleString());
  const tps = (v) => (v === null || v === undefined ? '-' : Number(v).toFixed(1));
  const pairs = (hex) => (hex ? hex.toUpperCase().match(/.{1,2}/g).join(':') : '-');
  const quads = (hex) => (hex ? hex.toUpperCase().match(/.{1,4}/g).join(' ') : '-');
  const short = (id) => (id || '-').slice(0, 8);
  const detailText = (e, skip) =>
    Object.entries(e)
      .filter(([k, v]) => !skip.includes(k) && v !== null && v !== '' && v !== undefined)
      .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`)
      .join(' ');

  // ----- components ---------------------------------------------------------------------------

  // Bars are kept by key across redraws, so the knob glides to its new place instead of jumping.
  let barCache = new Map();
  const level = (f) => (f >= 0.9 ? 'bad' : f >= 0.75 ? 'warn' : '');

  function bar(value, max, opts = {}) {
    const f = max > 0 ? Math.max(0, Math.min(1, (value || 0) / max)) : 0;
    const pct = (f * 100).toFixed(2) + '%';
    const cls = ['bar', opts.thin && 'thin', opts.level === undefined ? level(f) : opts.level].filter(Boolean).join(' ');
    let el = opts.key && barCache.get(opts.key);
    if (!el) {
      el = h('div', { role: 'meter', 'aria-valuemin': '0', 'aria-valuemax': '100' }, h('div', { class: 'bar-fill' }), h('div', { class: 'bar-knob' }));
      if (opts.key) barCache.set(opts.key, el);
    }
    el.className = cls;
    el.setAttribute('aria-valuenow', String(Math.round(f * 100)));
    el.setAttribute('aria-label', opts.label || '');
    el.firstChild.style.width = pct;
    el.lastChild.style.left = pct;
    return el;
  }

  function meter(label, valueText, value, max, opts = {}) {
    return h(
      'div',
      { class: 'meter' },
      h('div', { class: 'meter-head' }, h('span', { text: label }), h('span', { class: 'v', text: valueText })),
      bar(value, max, { label, ...opts }),
    );
  }

  function smooth(p) {
    let d = `M${p[0][0].toFixed(1)} ${p[0][1].toFixed(1)}`;
    for (let i = 0; i < p.length - 1; i++) {
      const p0 = p[i - 1] || p[i], p1 = p[i], p2 = p[i + 1], p3 = p[i + 2] || p2;
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
      const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
    }
    return d;
  }

  // The reference's translucent waveform: up to two series, blue under white.
  function wave(series, max, label) {
    const W = 600, H = 100;
    const el = svg('svg', { class: 'wave', viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none', role: 'img', 'aria-label': label });
    series.forEach((values, i) => {
      if (!values || values.length < 2) return;
      const top = max || Math.max(1, ...values);
      const pts = values.map((v, j) => [(j / (values.length - 1)) * W, H - 3 - Math.max(0, Math.min(1, (v || 0) / top)) * (H - 12)]);
      const line = smooth(pts);
      el.append(
        svg('path', { class: 'w' + (i + 1), d: `${line} L${W} ${H} L0 ${H} Z` }),
        svg('path', { class: 's' + (i + 1), d: line, 'vector-effect': 'non-scaling-stroke' }),
      );
    });
    return el;
  }

  const DOTS = {
    lending: 'ok', yielding: 'warn', paused: 'warn', offline: 'bad', incompatible: 'x',
    streaming: 'ok', recent: 'warn', idle: 'idle', suspended: 'bad', revoked: 'x',
    active: 'ok', online: 'ok', connected: 'ok',
  };
  const dot = (status) => h('span', { class: 'dot ' + (DOTS[status] || 'idle'), title: status || '' });
  const status = (s, extra) => h('span', { class: 'status' }, dot(s), s, extra ? h('span', { class: 'faint', text: extra }) : null);

  function kv(rows) {
    return h('dl', { class: 'kv' }, rows.filter(Boolean).map(([k, v]) => [h('dt', { text: k }), h('dd', null, v)]));
  }

  function card(title, ...kids) {
    return h('section', { class: 'card' }, title ? h('h2', { text: title }) : null, kids);
  }

  function cardHead(title, actions, ...kids) {
    return h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { text: title }), actions), kids);
  }

  function empty(text, iconName = 'inbox') {
    return h('div', { class: 'empty' }, icon(iconName, 28), text);
  }

  function table(columns, rows, opts = {}) {
    if (!rows.length) return empty(opts.empty || 'Nothing here yet');
    return h(
      'div',
      { class: 'tbl-wrap' },
      h(
        'table',
        null,
        h('thead', null, h('tr', null, columns.map((c) => h('th', { text: c, scope: 'col' })))),
        h(
          'tbody',
          null,
          rows.map((r) =>
            h(
              'tr',
              {
                class: [r.onclick && 'click', r.cls].filter(Boolean).join(' '),
                tabIndex: r.onclick ? 0 : null,
                onclick: r.onclick || null,
                onkeydown: r.onclick ? (e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), r.onclick()) : null,
              },
              r.cells.map((c, i) => h('td', { class: (opts.cls && opts.cls[i]) || null }, c)),
            ),
          ),
        ),
      ),
    );
  }

  function btn(label, onclick, opts = {}) {
    return h('button', { type: 'button', class: 'btn ' + (opts.kind || ''), onclick, disabled: opts.disabled, title: opts.title }, opts.icon ? icon(opts.icon, 16) : null, label);
  }

  function searchBox(placeholder, onInput, value = '') {
    const input = h('input', { type: 'search', placeholder, value, 'aria-label': placeholder, oninput: (e) => onInput(e.target.value), onkeydown: (e) => e.key === 'Escape' && ((e.target.value = ''), onInput('')) });
    return h('div', { class: 'search' }, icon('search', 16), input);
  }

  function warnings(list, bad = false) {
    if (!list.length) return null;
    return h('div', { class: 'warn-list' }, list.map((w) => h('div', { class: 'warning' + (bad ? ' bad' : '') }, icon('alert', 16), h('span', { text: w }))));
  }

  function copyRow(text) {
    return h('div', { class: 'copy' }, h('code', { text }), h('button', { type: 'button', class: 'btn small', onclick: () => copy(text) }, icon('copy', 14), 'Copy'));
  }

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast('Copied', null, 'ok', 2000);
    } catch {
      toast('Copy failed', 'Select the text and copy it yourself.', 'warn');
    }
  }

  async function qrImage(text) {
    const box = h('div', { class: 'qr', role: 'img', 'aria-label': 'QR code' });
    try {
      const svgText = await own('qr', { text });
      const url = URL.createObjectURL(new Blob([svgText], { type: 'image/svg+xml' }));
      box.append(h('img', { src: url, alt: 'QR code', onload: () => URL.revokeObjectURL(url) }));
    } catch (e) {
      box.append(h('p', { class: 'muted', text: e.message }));
    }
    return box;
  }

  // ----- toasts and dialogs -------------------------------------------------------------------

  function toast(title, body, kind = 'info', timeout = 7000) {
    const el = h(
      'div',
      { class: 'toast ' + kind },
      h('div', null, h('div', { class: 't-title', text: title }), body ? h('div', { class: 't-body', text: body }) : null),
      h('button', { type: 'button', class: 'icon-btn close', 'aria-label': 'Dismiss', onclick: () => el.remove() }, icon('x', 16)),
    );
    $('#toasts').append(el);
    setTimeout(() => el.remove(), timeout);
    while ($('#toasts').children.length > 5) $('#toasts').firstChild.remove();
  }

  // One dialog at a time; resolves with the value given to `done` (or null on Escape).
  function dialog(title, build) {
    const d = $('#dialog');
    return new Promise((resolve) => {
      let result = null;
      const done = (value) => {
        result = value;
        d.close();
      };
      d.replaceChildren(
        h('div', { class: 'dialog-body' }, h('h2', { id: 'dialog-title', text: title }), build.body(done)),
        h('div', { class: 'dialog-foot' }, build.foot(done)),
      );
      d.addEventListener('close', () => resolve(result), { once: true });
      d.showModal();
      const first = d.querySelector('input, textarea, select') || d.querySelector('.dialog-foot .btn');
      if (first) first.focus();
    });
  }

  function confirmBox(title, message, opts = {}) {
    return dialog(title, {
      body: () => h('p', { class: 'msg', text: message }),
      foot: (done) => [btn('Cancel', () => done(false)), btn(opts.ok || 'Confirm', () => done(true), { kind: opts.danger === false ? 'primary' : 'solid-danger' })],
    }).then(Boolean);
  }

  function promptBox(title, label, value = '', opts = {}) {
    const input = opts.multiline
      ? h('textarea', { 'aria-label': label, value })
      : h('input', { type: 'text', 'aria-label': label, value, placeholder: opts.placeholder || '' });
    return dialog(title, {
      body: (done) => {
        if (!opts.multiline) input.addEventListener('keydown', (e) => e.key === 'Enter' && done(input.value));
        return h('div', { class: 'field' }, h('span', { class: 'label', text: label }), input);
      },
      foot: (done) => [btn('Cancel', () => done(null)), btn(opts.ok || 'Save', () => done(input.value), { kind: 'primary' })],
    });
  }

  function messageBox(title, ...kids) {
    return dialog(title, { body: () => h('div', { class: 'stack' }, kids), foot: (done) => btn('Done', () => done(true), { kind: 'primary' }) });
  }

  // Run an admin action: errors become a toast; the screen redraws right after.
  async function act(fn, success) {
    try {
      const result = await fn();
      if (success) toast(typeof success === 'function' ? success(result) : success, null, 'ok', 4000);
      tick(true);
      return result;
    } catch (e) {
      if (e.status === 401) return signedOut();
      toast('That didn’t work', e.message, 'bad');
      return null;
    }
  }

  // ----- shared state -------------------------------------------------------------------------

  const S = {
    info: { hub: false, gate: false },
    hub: null, // hub `status`
    gate: null, // gate `dashboard`
    warnings: [], // gate warnings found at startup
    names: new Map(), // device id -> name, for toasts
    history: { gpu: [], cpu: [], req: [], vram: [] },
    seenHub: null,
    seenAudit: null,
    online: true,
  };
  const HISTORY = 90;

  function sample() {
    const push = (list, v) => {
      list.push(v);
      if (list.length > HISTORY) list.shift();
    };
    const hw = S.hub && S.hub.hub_hardware;
    const live = (hw && hw.live) || {};
    const gpus = live.gpus || [];
    push(S.history.gpu, gpus.length ? Math.max(...gpus.map((g) => g.util || 0)) : 0);
    push(S.history.cpu, live.cpu_percent || 0);
    const used = gpus.reduce((a, g) => a + (g.vram_used || 0), 0), total = gpus.reduce((a, g) => a + (g.vram_total || 0), 0);
    push(S.history.vram, total ? (used / total) * 100 : 0);
    push(S.history.req, S.hub ? S.hub.requests.last_minute : S.gate ? S.gate.requests_last_minute : 0);
  }
  for (const list of Object.values(S.history)) while (list.length < HISTORY) list.push(0);

  // ----- views ----------------------------------------------------------------------------------

  const views = {};

  // Overview: everything at a glance (the TUI's Overview and the gate's Dashboard together).
  views.overview = {
    title: 'Overview',
    mount(root) {
      this.root = root;
    },
    async update() {
      const st = S.hub, gd = S.gate;
      const allWarnings = [...((st && st.warnings) || []), ...S.warnings];
      if (st && !st.ollama.reachable) allWarnings.unshift(`Ollama isn't answering at ${st.ollama.url}${st.ollama.error ? ` (${st.ollama.error})` : ''}`);
      let ollamaAlone = null;
      if (!st && S.info.gate) ollamaAlone = await own('ollama').catch(() => null);
      if (ollamaAlone && !ollamaAlone.reachable) allWarnings.unshift(`Ollama isn't answering at ${ollamaAlone.url}`);
      this.root.replaceChildren(
        h('div', { class: 'stack' }, warnings(allWarnings), this.hero(st, gd), this.stats(st, gd), h('div', { class: 'grid cols-2' }, this.models(st, ollamaAlone), this.requests(st)), h('div', { class: 'grid cols-2' }, this.system(st, gd), this.events(st))),
      );
    },
    hero(st, gd) {
      if (!st) {
        return h(
          'section',
          { class: 'card hero' },
          h('div', { class: 'hero-title' }, h('span', { class: 'big', text: 'The gate' }), h('span', { class: 'pill indigo', text: `${num(gd.requests_last_minute)} requests/min` })),
          wave([S.history.req], 0, 'Requests per minute, last 90 seconds'),
          h('div', { class: 'wave-legend' }, h('span', null, h('span', { class: 'swatch s-blue' }), 'Requests per minute')),
        );
      }
      const hw = st.hub_hardware || {};
      const live = hw.live || {};
      const liveGpus = new Map((live.gpus || []).map((g) => [g.index, g]));
      const meters = (hw.gpus || []).map((g, i) => {
        const lg = liveGpus.get(g.index) || {};
        const total = lg.vram_total || g.vram_total || 0, used = lg.vram_used || 0;
        return meter(`${g.name || 'GPU'} VRAM`, `${gib(used)} / ${gib(total)} GB${lg.util !== undefined && lg.util !== null ? ` · ${lg.util}% busy` : ''}`, used, total, { key: 'hub-vram-' + i });
      });
      if (!(hw.gpus || []).length) meters.push(h('p', { class: 'warn-t', text: 'No GPU found on the hub: it runs models on the CPU.' }));
      if (live.cpu_percent !== undefined && live.cpu_percent !== null) meters.push(meter('CPU', `${live.cpu_percent.toFixed(0)}%`, live.cpu_percent, 100, { key: 'hub-cpu' }));
      if (live.ram_total) meters.push(meter('RAM', `${gib(live.ram_used)} / ${gib(live.ram_total)} GB`, live.ram_used, live.ram_total, { key: 'hub-ram' }));
      const o = st.ollama;
      return h(
        'section',
        { class: 'card hero' },
        h(
          'div',
          { class: 'hero-title' },
          h('div', null, h('div', { class: 'big', text: hw.hostname || 'This hub' }), h('div', { class: 'muted', text: [hw.cpu && hw.cpu.model, hw.os && `${hw.os} ${hw.arch || ''}`].filter(Boolean).join(' · ') })),
          h('div', { class: 'row' }, h('span', { class: 'pill ' + (o.reachable ? 'ok' : 'bad') }, dot(o.reachable ? 'online' : 'offline'), o.reachable ? `Ollama ${o.version}` : 'Ollama down'), h('span', { class: 'pill' }, icon('clock', 14), 'up ' + dur(st.uptime_s))),
        ),
        wave([S.history.gpu, S.history.cpu], 100, 'GPU and CPU use, last 90 seconds'),
        h('div', { class: 'spread' }, h('div', { class: 'wave-legend' }, h('span', null, h('span', { class: 'swatch s-blue' }), 'GPU busy'), h('span', null, h('span', { class: 'swatch s-white' }), 'CPU')), h('span', { class: 'faint', text: 'last 90 s' })),
        h('div', { class: 'grid cols-2', style: { marginTop: '14px' } }, meters),
      );
    },
    stats(st, gd) {
      const tiles = [];
      const tile = (label, iconName, value, sub) => h('div', { class: 'card stat' }, h('div', { class: 'label' }, icon(iconName, 15), label), h('div', { class: 'value', text: value }), h('div', { class: 'sub', text: sub }));
      if (st) {
        const q = st.queue, r = st.requests, nodes = st.nodes;
        const lending = nodes.filter((n) => n.status === 'lending');
        const waiting = Object.entries(q.waiting_by_priority).filter(([, v]) => v).map(([p, v]) => `${v} ${p}`).join(', ') || 'none waiting';
        tiles.push(
          tile('Requests', 'activity', `${num(r.last_minute)}/min`, `${num(r.total)} total · ${num(r.failed)} failed`),
          tile('Queue', 'gauge', `${q.active} / ${q.capacity}`, waiting),
          tile('Helpers', 'server', `${lending.length} lending`, `${nodes.filter((n) => n.connected).length} connected · ${gib(lending.reduce((a, n) => a + n.vram_lendable, 0))} GB VRAM free to lend`),
        );
      }
      if (gd) {
        tiles.push(
          tile('Devices', 'phone', `${gd.devices_active} active`, `${gd.devices} paired · ${gd.active_streams} streaming`),
          tile('Tokens today', 'zap', num(gd.tokens_today), `${num(gd.requests_today)} remote requests today`),
        );
      }
      return h('div', { class: 'stats' }, tiles);
    },
    models(st, alone) {
      const models = st ? st.ollama.models : alone ? alone.models.map((m) => ({ ...m, vram_percent: m.size ? Math.min(100, Math.floor((m.size_vram * 100) / m.size)) : 100, engine: 'ollama' })) : [];
      return card(
        'Loaded models',
        models.length
          ? h(
              'div',
              { class: 'models-live' },
              models.map((m) =>
                h(
                  'div',
                  { class: 'model-line' },
                  h('span', { class: 'name', text: m.name, title: m.name }),
                  h('span', { class: 'meta', text: `${bytes(m.size)} · ${m.engine}${m.last_gen_tps ? ` · ${tps(m.last_gen_tps)} tok/s` : ''}` }),
                  bar(m.vram_percent, 100, { key: 'model-' + m.name, level: m.spilled ? 'warn' : '', label: `${m.name}: ${m.vram_percent}% in VRAM` }),
                  h('span', { class: 'hint', text: `${m.vram_percent}% in VRAM${m.spilled ? ' (the rest on the CPU: slower)' : ''}` }),
                ),
              ),
            )
          : empty('No model loaded right now', 'box'),
      );
    },
    requests(st) {
      if (!st) return card('Active requests', empty('The hub isn’t running in this process', 'activity'));
      return card(
        'Active requests',
        table(
          ['State', 'Priority', 'Age', 'Model', 'Path'],
          st.streams.map((s) => ({ cells: [h('span', { class: 'pill ' + (s.state === 'running' ? 'indigo' : '') }, s.state === 'running' ? h('span', { class: 'dot ok live-dot' }) : null, s.state), s.priority, `${s.age_s.toFixed(0)}s`, s.model, h('code', { text: s.path })] })),
          { empty: 'Nothing running right now' },
        ),
      );
    },
    system(st, gd) {
      const rows = [];
      if (st) {
        const c = st.control;
        rows.push(['Front door', h('code', { text: st.frontdoor.url })]);
        rows.push(['Ollama', st.ollama.reachable ? `${st.ollama.version} at ${st.ollama.url}` : h('span', { class: 'bad-t', text: `not answering at ${st.ollama.url}` })]);
        rows.push(['Helpers join', controlText(c)]);
        if (c.enabled && c.fingerprint) rows.push(['Hub key', h('code', { text: quads(c.fingerprint) })]);
        const session = st.split && st.split.session;
        if (session) {
          const plan = session.plan || {};
          let where = (plan.devices || []).map((d) => `${d.label} ${d.layers}`).join(' · ');
          if (plan.cpu_layers) where += ` · hub CPU ${plan.cpu_layers}`;
          rows.push(['Split mode', `${session.model} ${session.state} · layers: ${where || '-'}`]);
        }
        const bans = Object.entries(c.bans || {});
        if (bans.length) rows.push(['Banned IPs', bans.map(([ip, left]) => `${ip} (${left === null ? 'until lifted' : left + 's'})`).join(', ')]);
      }
      if (gd) {
        rows.push(['Gate address', h('code', { text: gd.base_url })]);
        rows.push(['TLS', gd.fingerprint ? h('span', null, gd.tls_mode + ' · ', h('code', { text: pairs(gd.fingerprint) })) : gd.tls_mode]);
        rows.push(['Network', gd.network_mode]);
        rows.push(['Pairing', gd.pairing ? `open · ${mmss(gd.pairing.expires_at - now())} left` : 'closed']);
        rows.push(['GeoIP', gd.geoip]);
        if (gd.audit_suppressed) rows.push(['Noisy events', `${gd.audit_suppressed} not logged (rate-capped)`]);
      }
      return card('This PC', kv(rows));
    },
    events(st) {
      const lines = [];
      if (st) {
        for (const e of st.events.slice(-8).reverse()) {
          lines.push(h('div', { class: 'event' }, h('span', { class: 't', text: clock(e.ts) }), h('span', { class: 'k' + (ALERT.has(e.kind) ? ' bad-t' : WARN.has(e.kind) ? ' warn-t' : ''), text: e.kind }), h('span', { class: 'd', text: detailText(e, ['seq', 'ts', 'kind']), title: detailText(e, ['seq', 'ts', 'kind']) })));
        }
      }
      return cardHead('Recent events', h('a', { href: '#/activity', class: 'btn small ghost' }, 'All activity'), lines.length ? h('div', { class: 'events' }, lines) : empty('Nothing has happened yet', 'activity'));
    },
  };

  const ALERT = new Set(['auth_failed', 'ip_banned', 'node_incompatible', 'node_kicked']);
  const WARN = new Set(['node_leave', 'lend_state', 'ollama_down', 'node_paused', 'split_failed']);

  function controlText(c) {
    if (c.enabled) return c.join && c.join.length ? `port ${c.port} · add a helper on the Pair page` : `port ${c.port}`;
    if (c.configured === false) return 'off (control.enabled = false in config.toml; helpers can’t join)';
    return 'not running: no usable cluster token, see the warnings (helpers can’t join)';
  }

  function link(l) {
    const parts = [];
    if (l.rtt_ms !== null && l.rtt_ms !== undefined) parts.push(`${Number(l.rtt_ms).toFixed(1)} ms`);
    if (l.down_mbps !== null && l.down_mbps !== undefined) parts.push(`${Number(l.down_mbps).toFixed(0)} Mbps`);
    else if (l.speed_mbps) parts.push(`${l.speed_mbps} Mbps link`);
    parts.push(l.kind || '?');
    return h('span', { class: l.kind === 'wifi' ? 'warn-t' : '', text: parts.join(' · ') });
  }

  const gpuNames = (gpus) => (!gpus.length ? 'CPU only' : gpus.length === 1 ? gpus[0].name || 'GPU' : `${gpus.length}× ${gpus[0].name || 'GPU'}`);

  // Helpers: the PCs that lend their GPUs (the TUI's Nodes and Node detail).
  views.helpers = {
    title: 'Helpers',
    filter: '',
    mount(root) {
      this.slot = h('div');
      root.replaceChildren(
        h('div', { class: 'stack' }, h('div', { class: 'spread' }, searchBox('Filter by name, IP, status, GPU…', (v) => ((this.filter = v), this.update())), btn('Add a helper PC', () => go('pair', null, 'helper'), { kind: 'primary', icon: 'plus' })), h('section', { class: 'card' }, this.slot)),
      );
    },
    update() {
      const needle = this.filter.toLowerCase();
      const nodes = S.hub.nodes.filter((n) => !needle || `${n.name} ${n.ip} ${n.status} ${gpuNames(n.gpus)} ${n.id}`.toLowerCase().includes(needle));
      this.slot.replaceChildren(
        table(
          ['', 'Name', 'Address', 'Status', 'GPU', 'VRAM total / free / lend', 'GPU', 'CPU · RAM', 'Link', 'Role', 'Tunnel'],
          nodes.map((n) => {
            const utils = n.gpus.map((g) => g.util).filter((u) => u !== null && u !== undefined);
            return {
              onclick: () => go('helpers', n.id),
              cells: [
                dot(n.status),
                n.name,
                h('code', { text: n.ip }),
                h('span', { class: n.status === 'incompatible' ? 'bad-t' : '', text: n.status }),
                gpuNames(n.gpus),
                n.gpus.length ? `${gib(n.vram_total)} / ${gib(n.vram_free)} / ${gib(n.vram_lendable)} GB` : `RAM ${gib(n.ram_lendable)} GB to lend`,
                utils.length ? `${Math.max(...utils)}%` : '-',
                n.cpu_percent !== null ? `${n.cpu_percent.toFixed(0)}% · ${n.ram_used !== null ? `${gib(n.ram_used)}/${gib(n.ram_total)} GB` : '-'}` : '-',
                link(n.link),
                n.role,
                h('span', { class: n.tunnel_effective === 'direct' ? 'warn-t' : '', text: n.tunnel_effective }),
              ],
            };
          }),
          { empty: needle ? 'No helper matches the filter' : 'No helper PCs yet. Add one: it lends its GPU to this hub.', cls: [null, 'name'] },
        ),
      );
    },
    drawer: {
      async open(id, body, actions) {
        this.actionsKey = null;
        const d = await hub('nodes.show', { ref: id });
        this.id = id;
        this.name = d.name;
        this.actionsEl = actions;
        this.body = body;
        this.render(d);
      },
      async update() {
        this.render(await hub('nodes.show', { ref: this.id }));
      },
      render(d) {
        const ref = this.id, name = d.name;
        $('#drawer-title').textContent = name;
        const actionsKey = [name, d.hub_paused, d.tunnel_mode].join('|');
        if (this.actionsKey !== actionsKey) {
          this.actionsKey = actionsKey;
          this.actionsEl.replaceChildren(
          btn(d.hub_paused ? 'Resume' : 'Pause', () => act(() => hub(d.hub_paused ? 'nodes.resume' : 'nodes.pause', { ref }), `${name}: ${d.hub_paused ? 'resumed' : 'paused (the hub won’t use it)'}`), { icon: d.hub_paused ? 'play' : 'pause' }),
          btn('Network test', async () => {
            toast(`Testing the network to ${name}…`, null, 'info', 4000);
            const r = await act(() => hub('nodes.net_test', { ref }));
            if (r) toast(name, `RTT ${r.rtt_ms} ms · hub→helper ${r.down_mbps} Mbps · helper→hub ${r.up_mbps} Mbps`, 'ok', 10000);
          }),
          btn('Tunnel test', async () => {
            toast(`Measuring the split-mode tunnel to ${name}…`, null, 'info', 4000);
            const r = await act(() => hub('nodes.tunnel_test', { ref }));
            if (r) toast(name, `secure ${r.secure.mbps} Mbps, RTT ${r.secure.rtt_ms} ms${r.overhead_pct !== null && r.overhead_pct !== undefined ? ` · encryption costs ${r.overhead_pct}%` : ''}`, 'ok', 10000);
          }),
          btn(d.tunnel_mode === 'direct' ? 'Use secure tunnel' : 'Use direct mode', async () => {
            const mode = d.tunnel_mode === 'direct' ? 'secure' : 'direct';
            if (mode === 'direct' && !(await confirmBox('Trusted-LAN direct mode', `Use direct mode for ${name}?\n\nSplit-mode traffic (model weights and activations) will cross your network UNENCRYPTED. Only for a cable LAN you fully trust. The helper’s owner must also allow it (allow_direct).`, { ok: 'Use direct mode' }))) return;
            act(() => hub('nodes.tunnel', { ref, mode }), `${name}: tunnel mode ${mode}`);
          }),
          btn('Kick', async () => (await confirmBox('Disconnect helper', `Disconnect ${name} now? It reconnects in a minute (pause it to stop using it).`, { ok: 'Kick' })) && act(() => hub('nodes.kick', { ref }), `Kicked ${name}`), { kind: 'danger' }),
          btn('Revoke', async () => {
            if (!(await confirmBox('Revoke helper', `Revoke ${name}? It is disconnected and must be paired again.`, { ok: 'Revoke' }))) return;
            const r = await act(() => hub('nodes.revoke', { ref }));
            if (r) toast(`Revoked ${name}`, r.note || 'It must be paired again to rejoin.', 'ok', r.note ? 12000 : 5000);
          }, { kind: 'danger' }),
          btn('Forget', async () => {
            if (!(await confirmBox('Forget helper', `Forget ${name} (its settings and history)?`, { ok: 'Forget' }))) return;
            if (await act(() => hub('nodes.forget', { ref }), `Forgot ${name}`)) go('helpers');
          }, { kind: 'danger' }),
        );
        }
        const caps = d.capabilities || {}, cpu = caps.cpu || {}, lend = d.lending || {};
        const caps_ = [lend.max_vram_gb ? `${lend.max_vram_gb} GB` : null, lend.max_vram_percent ? `${lend.max_vram_percent}%` : null].filter(Boolean);
        const allowed = [lend.allow_cpu && 'CPU', lend.allow_direct && 'direct mode'].filter(Boolean);
        const rules = `VRAM cap ${caps_.join(' and ') || 'none'} · GPUs ${(lend.gpus || []).join(', ') || 'all'} · also allows ${allowed.join(', ') || 'nothing else'}`;
        const hist = (d.history || []).slice(-120);
        const series = (i, scale = 1) => hist.map((x) => (x[i] || 0) / scale);
        const peak = (v, unit) => (v.length ? `now ${v[v.length - 1].toFixed(0)}${unit}, peak ${Math.max(...v).toFixed(0)}${unit}` : 'no data yet');
        const gpuU = series(1), vram = series(2, GiB), cpuU = series(3);
        const vramTotal = (d.gpus || []).reduce((a, g) => a + (g.vram_total || 0), 0) / GiB;
        const spark = (label, values, max, unit) => h('div', { class: 'card spark-card' }, h('div', { class: 'spread' }, h('h3', { text: label }), h('span', { class: 'faint', text: peak(values, unit) })), wave([values], max, label));
        this.body.replaceChildren(
          h('div', { class: 'row' }, status(d.status, d.lend_reason ? `(${d.lend_reason})` : null), d.hub_paused ? h('span', { class: 'pill warn', text: 'paused by you' }) : null, d.remote ? h('span', { class: 'pill indigo', text: 'remote (Tailscale)' }) : null),
          warnings(d.warnings || []),
          card(
            null,
            kv([
              ['ID', h('code', { text: d.id })],
              ['Address', h('code', { text: d.ip })],
              ['Agent', `${d.agent_version || '-'} (protocol ${d.protocol || '-'})`],
              ['System', `${caps.os || '?'} ${caps.os_release || ''} ${caps.arch || ''}`],
              ['CPU', `${cpu.model || '?'} · ${cpu.cores || '?'} cores / ${cpu.threads || '?'} threads`],
              ['RAM', `${gib(d.ram_used)} / ${gib(d.ram_total)} GB`],
              ['Backends', (caps.backends || []).join(', ') || '-'],
              ['Link', link(d.link || {})],
              ['Tunnel', `${d.tunnel_effective} (requested ${d.tunnel_mode})`],
              ['Lending rules', rules],
              ['Lendable now', `${gib(d.vram_lendable)} GB VRAM, ${gib(d.ram_lendable || 0)} GB RAM`],
              ['Connected', d.connected ? ago(d.connected_at) : `offline, last seen ${ago(d.last_seen)}`],
            ]),
          ),
          d.gpus && d.gpus.length
            ? card(
                'GPUs',
                table(
                  ['GPU', 'Backend', 'VRAM', 'Busy', 'Temp'],
                  d.gpus.map((g) => ({ cells: [g.name, g.backend, meter('', `${gib(g.vram_used)} / ${gib(g.vram_total)} GB`, g.vram_used, g.vram_total, { thin: true }), g.util !== null && g.util !== undefined ? g.util + '%' : '-', g.temp !== null && g.temp !== undefined ? g.temp + '°C' : '-'] })),
                ),
              )
            : null,
          h('div', { class: 'grid cols-3' }, spark('GPU busy', gpuU, 100, '%'), spark('VRAM used', vram, vramTotal || 0, ' GB'), spark('CPU', cpuU, 100, '%')),
          card(
            'Network tests',
            table(
              ['When', 'RTT', 'Hub → helper', 'Helper → hub', 'Link'],
              (d.net_tests || []).slice(-10).reverse().map((r) => ({ cells: [stamp(r.ts), `${r.rtt_ms ?? '-'} ms`, `${r.down_mbps ?? '-'} Mbps`, `${r.up_mbps ?? '-'} Mbps`, r.link || '-'] })),
              { empty: 'No network test yet: press Network test above' },
            ),
          ),
          card('Split-mode tunnel', d.tunnel_test ? h('div', { class: 'stack' }, tunnelLines(d.tunnel_test).map((l) => h('code', { text: l }))) : empty('No tunnel test yet: press Tunnel test above', 'zap')),
        );
      },
    },
  };

  function tunnelLines(r) {
    const lines = [];
    for (const mode of ['secure', 'direct']) {
      const m = r[mode];
      if (m && typeof m === 'object') lines.push(`${mode.padEnd(7)} RTT ${m.rtt_ms} ms (p95 ${m.rtt_p95_ms}), ${m.mbps} Mbps, connect ${m.connect_ms} ms`);
    }
    if (r.overhead_pct !== null && r.overhead_pct !== undefined) lines.push(`Encryption costs ${r.overhead_pct}% throughput and ${r.rtt_overhead_ms} ms per round trip.`);
    return lines;
  }

  // Models: what runs where, and the planner's choice (the TUI's Models & plans).
  views.models = {
    title: 'Models',
    mount(root) {
      this.progress = h('div');
      this.slot = h('div');
      root.replaceChildren(
        h(
          'div',
          { class: 'stack' },
          this.progress,
          h(
            'section',
            { class: 'card' },
            h('p', { class: 'hint', style: { marginBottom: '12px' }, text: 'Automatic: a model that doesn’t fit the hub runs split across helpers only if a benchmark shows it at least planner.min_gain faster than Ollama alone. Open a model to benchmark it, pin it to split mode, or keep it local. “~” = a rough estimate (size + 20 %).' }),
            this.slot,
          ),
        ),
      );
    },
    async update() {
      const [models, prog] = await Promise.all([hub('models.list'), own('progress')]);
      this.list = models;
      const parts = [];
      if (prog.benchmark) {
        const b = prog.benchmark;
        parts.push(h('div', { class: 'row' }, h('span', { class: 'dot ok live-dot' }), h('strong', { text: `Benchmarking ${b.model}` }), h('span', { class: 'muted', text: `(${b.automatic ? 'automatic' : 'by you'}): ${b.stage} · ${dur(b.elapsed)}` })));
      }
      if (prog.split) {
        const sp = prog.split;
        if (sp.loading && sp.expected) {
          const done = Math.min(1, sp.sent / sp.expected);
          const eta = done > 0.02 && done < 1 ? ` · about ${dur(sp.elapsed / done - sp.elapsed)} left` : '';
          parts.push(meter(`Sending ${sp.model} to the helpers`, `${bytes(sp.sent)} of ${bytes(sp.expected)}${eta}`, sp.sent, sp.expected, { key: 'transfer', level: '' }));
        } else {
          parts.push(h('div', { class: 'spread' }, h('div', { class: 'row' }, h('span', { class: 'dot ok' }), h('strong', { text: `${sp.model} in split mode` }), h('span', { class: 'muted', text: sp.state })), btn('Stop split mode', async () => (await confirmBox('Stop split mode', `Stop running ${sp.model} across the helpers? The next request loads it again.`, { ok: 'Stop' })) && act(() => hub('split.stop'), 'Split mode stopped'), { kind: 'danger', icon: 'stop' })));
        }
      }
      this.progress.replaceChildren(parts.length ? h('section', { class: 'card' }, h('div', { class: 'stack' }, parts)) : '');
      this.slot.replaceChildren(
        table(
          ['Model', 'Size', 'Quant', 'Loaded', 'Fits the hub', 'Runs on', 'Mode', 'Ollama tok/s', 'Split tok/s', 'Why'],
          models.map((m) => {
            let fits = m.fits === null ? '?' : m.fits ? 'yes' : 'no → helpers';
            if (m.fits !== null && !m.fits_estimated) fits += ' ~';
            return {
              onclick: () => go('models', m.name),
              cells: [
                m.name,
                bytes(m.size),
                m.quantization,
                m.loaded ? h('span', { class: m.vram_percent < 100 ? 'warn-t' : '', text: `${m.vram_percent}% VRAM` }) : '-',
                h('span', { class: m.fits === false ? 'warn-t' : '', text: fits }),
                h('span', { class: m.plan === 'split' ? 'pill indigo' : 'pill' }, m.running_split ? h('span', { class: 'dot ok live-dot' }) : null, m.plan),
                m.plan_mode,
                tps(m.plan_local_tps),
                tps(m.plan_split_tps),
                h('span', { class: m.plan_degraded ? 'warn-t' : '', text: m.plan_why }),
              ],
            };
          }),
          { empty: 'Ollama has no models yet: `ollama pull` one', cls: ['name', 'nowrap', null, 'nowrap', 'nowrap', null, null, 'num', 'num', 'wrap'] },
        ),
      );
    },
    drawer: {
      async open(name, body, actions) {
        this.name = name;
        this.body = body;
        this.actionsEl = actions;
        $('#drawer-title').textContent = name;
        this.facts = h('div', null, empty('Reading the model…', 'box'));
        hub('models.show', { model: name }).then((info) => this.facts.replaceChildren(this.renderFacts(info)), (e) => this.facts.replaceChildren(h('p', { class: 'bad-t', text: e.message })));
        await this.update();
      },
      async update() {
        const m = (views.models.list || (await hub('models.list'))).find((x) => x.name === this.name);
        if (!m) return this.body.replaceChildren(empty('This model is gone', 'box'));
        const model = this.name;
        if (!this.actionsEl.firstChild) this.actionsEl.replaceChildren(
          btn('Benchmark', async () => {
            toast(`Benchmarking ${model}`, 'Ollama, then split mode. This can take minutes…', 'info', 6000);
            const r = await act(() => hub('models.benchmark', { model }));
            if (r) toast(model, `${r.choice || '-'}: ${r.reason || ''}`, 'ok', 15000);
          }, { kind: 'primary', icon: 'gauge' }),
          btn('Pin to split mode', async () => (await confirmBox('Pin to split mode', `Always run ${model} in split mode, even if a benchmark says Ollama is faster?\n\n“Automatic” returns to letting the benchmark decide.`, { ok: 'Pin', danger: false })) && act(() => hub('models.pin', { model, engine: 'split' }), `${model}: pinned to split mode`)),
          btn('Always local', () => act(() => hub('models.force_local', { model }), `${model}: always local Ollama`)),
          btn('Automatic', () => act(() => hub('models.unpin', { model }), (r) => `${model}: automatic: ${r.why}`)),
        );
        this.body.replaceChildren(
          card(
            null,
            kv([
              ['Size', `${bytes(m.size)} · ${m.parameters || '?'} parameters · ${m.quantization || '?'}`],
              ['Loaded', m.loaded ? `${m.vram_percent}% in VRAM${m.spilled ? ' (part on the CPU)' : ''}` : 'no'],
              ['Fits the hub', m.fits === null ? 'unknown' : m.fits ? 'yes' : 'no: needs helpers'],
              ['Runs on', `${m.plan}${m.running_split ? ' (running now)' : ''}`],
              ['Mode', m.plan_mode],
              ['Why', m.plan_why],
              ['Speed', `Ollama ${tps(m.plan_local_tps)} tok/s · split ${tps(m.plan_split_tps)} tok/s`],
              m.plan_auto_benchmark_stopped ? ['Auto benchmark', m.plan_auto_benchmark_stopped] : null,
            ]),
          ),
          this.facts,
        );
      },
      renderFacts(info) {
        const facts = Object.entries(info.facts || {}).filter(([, v]) => v !== null && typeof v !== 'object');
        return h(
          'div',
          { class: 'stack' },
          facts.length ? card('What the planner knows', kv(facts.map(([k, v]) => [k.replace(/_/g, ' '), typeof v === 'number' && v > 1e6 && /size|weights|vram|kv|needed|bytes|memory/.test(k) ? bytes(v) : String(v)]))) : null,
          card(
            'Benchmarks',
            table(
              ['When', 'Engine', 'Speed', 'Load', 'Result'],
              (info.benchmarks || []).slice().reverse().map((b) => ({
                cells: [
                  stamp(b.ts),
                  b.engine === 'local' ? 'Ollama' : b.engine,
                  b.ok ? `${tps(b.gen_tps)} tok/s` : '-',
                  b.ok && b.load_s ? dur(b.load_s) : '-',
                  b.ok ? h('span', { class: 'ok-t', text: 'ok' }) : h('span', { class: 'bad-t', text: b.error || 'failed' }),
                ],
              })),
              { empty: 'Not benchmarked yet', cls: ['nowrap', null, 'nowrap', null, 'wrap'] },
            ),
          ),
        );
      },
    },
  };

  // Devices: phones, laptops and browsers paired with the gate.
  views.devices = {
    title: 'Devices',
    filter: '',
    mount(root) {
      this.slot = h('div');
      root.replaceChildren(h('div', { class: 'stack' }, h('div', { class: 'spread' }, searchBox('Search name, ID, IP, client…', (v) => ((this.filter = v), this.draw())), btn('Pair a device', () => go('pair'), { kind: 'primary', icon: 'plus' })), h('section', { class: 'card' }, this.slot)));
    },
    async update() {
      const [devices, identities] = await Promise.all([gate('devices.list'), gate('identities.list').catch(() => [])]);
      this.devices = devices;
      this.linked = new Set(identities.filter((i) => (i.roles || []).length > 1 && i.client).map((i) => i.client.id || i.id));
      for (const d of devices) S.names.set(d.id, d.name);
      this.draw();
    },
    draw() {
      if (!this.devices) return;
      const needle = this.filter.toLowerCase();
      const rows = this.devices
        .slice()
        .sort((a, b) => a.paired_at - b.paired_at)
        .filter((d) => !needle || ['name', 'id', 'last_ip', 'client', 'user_agent'].map((k) => d[k] || '').join(' ').toLowerCase().includes(needle))
        .map((d) => {
          let nowText = d.current_models.join(', ') || (d.active_streams ? `${d.active_streams} stream(s)` : '');
          if (d.tokens_per_second) nowText += ` · ${d.tokens_per_second} tok/s`;
          const limit = d.limits.tokens_per_day && d.limits.tokens_per_day + d.lend_bonus_today;
          return {
            onclick: () => go('devices', d.id),
            cells: [
              dot(d.activity),
              h('span', null, d.name, this.linked.has(d.id) ? h('span', { class: 'pill indigo', style: { marginLeft: '8px' }, text: '+ helper' }) : null),
              h('code', { text: short(d.id) }),
              h('code', { text: d.last_country ? `${d.last_ip} (${d.last_country})` : d.last_ip || '-' }),
              d.client,
              d.paired_via,
              ago(d.last_seen),
              nowText,
              num(d.requests_today),
              limit ? meter('', `${num(d.tokens_today)} / ${num(limit)}`, d.tokens_today, limit, { thin: true, key: 'quota-' + d.id }) : num(d.tokens_today),
            ],
          };
        });
      this.slot.replaceChildren(table(['', 'Name', 'ID', 'IP', 'Client', 'Paired by', 'Last seen', 'Now', 'Requests today', 'Tokens today'], rows, { empty: needle ? 'No device matches the search' : 'No device paired yet. Pair one: a phone, laptop or browser.', cls: [null, 'name'] }));
    },
    drawer: {
      async open(id, body, actions) {
        this.actionsKey = null;
        this.id = id;
        this.body = body;
        this.actionsEl = actions;
        this.info = h('div', { class: 'stack' });
        this.form = h('div');
        body.replaceChildren(this.info, this.form);
        const d = await gate('devices.show', { ref: id });
        this.limitsForm(d);
        this.render(d);
      },
      async update() {
        this.render(await gate('devices.show', { ref: this.id }));
      },
      render(d) {
        const ref = this.id, name = d.name;
        $('#drawer-title').textContent = name;
        const linked = views.devices.linked && views.devices.linked.has(d.id);
        const actionsKey = [name, d.status, d.last_ip, linked, d.notes].join('|');
        if (this.actionsKey !== actionsKey) {
          this.actionsKey = actionsKey;
          this.actionsEl.replaceChildren(
          btn('Rename', async () => {
            const v = await promptBox('Rename device', 'New name', name);
            if (v !== null) act(() => gate('devices.rename', { ref, name: v }), 'Renamed');
          }),
          btn('Notes', async () => {
            const v = await promptBox('Notes', 'Notes about this device', d.notes || '', { multiline: true });
            if (v !== null) act(() => gate('devices.notes', { ref, notes: v }), 'Notes saved');
          }),
          d.status === 'suspended'
            ? btn('Resume', async () => (await confirmBox('Resume device', `Resume ${name}?`, { danger: false, ok: 'Resume' })) && act(() => gate('devices.resume', { ref }), `${name} resumed`), { icon: 'play' })
            : d.status === 'active'
              ? btn('Suspend', async () => (await confirmBox('Suspend device', `Suspend ${name}? Its requests are cut until you resume it.`, { ok: 'Suspend' })) && act(() => gate('devices.suspend', { ref }), `${name} suspended`), { icon: 'pause' })
              : null,
          btn('New token', async () => {
            if (!(await confirmBox('Rotate token', `Issue a new token for ${name}? The old one stops working.`, { danger: false, ok: 'Issue token' }))) return;
            const r = await act(() => gate('devices.rotate', { ref }));
            if (r) messageBox('Token rotated', h('p', { class: 'muted', text: 'Shown once. Give it to the device; the old one no longer works.' }), h('div', { class: 'secret', text: r.token }), copyRow(r.token));
          }),
          d.last_ip ? btn('Ban its IP', async () => (await confirmBox('Ban IP', `Ban ${d.last_ip} until you lift it, and suspend ${name} (its last IP)?`, { ok: 'Ban' })) && act(() => gate('devices.ban_ip', { ref }), `Banned ${d.last_ip}`), { kind: 'danger' }) : null,
          btn('Revoke', async () => {
            if (!(await confirmBox('Revoke device', `Revoke ${name}${linked ? ' as a client and as a helper' : ''}? It must pair again.`, { ok: 'Revoke' }))) return;
            if (await act(() => gate(linked ? 'identities.revoke' : 'devices.revoke', { ref }), `${name} revoked`)) go('devices');
          }, { kind: 'danger' }),
        );
        }
        const lim = d.limits;
        const inf = (v) => (v === 0 ? '∞' : num(v));
        const quota = lim.tokens_per_day && lim.tokens_per_day + d.lend_bonus_today;
        this.info.replaceChildren(
          h('div', { class: 'row' }, status(d.activity), h('span', { class: 'pill ' + (d.status === 'active' ? 'ok' : 'bad'), text: d.status }), linked ? h('span', { class: 'pill indigo', text: 'also a helper' }) : null),
          quota ? card('Today’s tokens', meter('', `${num(d.tokens_today)} of ${num(quota)}${d.lend_bonus_today ? ` (incl. ${num(d.lend_bonus_today)} for lending)` : ''}`, d.tokens_today, quota, { key: 'dq-' + d.id })) : null,
          card(
            null,
            kv([
              ['Device ID', h('code', { text: d.id })],
              ['Paired', `by ${d.paired_via} at ${stamp(d.paired_at)}`],
              ['Last seen', `${ago(d.last_seen)} (${stamp(d.last_seen)})`],
              ['Address', h('code', { text: `${d.last_ip || '-'}:${d.last_port || '-'}${d.last_country ? ` (${d.last_country})` : ''}` })],
              ['Client', d.client],
              ['User agent', h('span', { class: 'muted', text: d.user_agent || '-' })],
              ['Active now', d.current_models.join(', ') || `${d.active_streams} stream(s)`],
              ['Requests', `${num(d.requests_today)} today · ${num(d.requests_month)} this month · ${num(d.requests_total)} total`],
              ['Tokens', `${num(d.tokens_today)} today · ${num(d.tokens_month)} this month · ${num(d.tokens_total)} total`],
              ['Limits', `${inf(lim.tokens_per_day)} tok/day · ${inf(lim.tokens_per_month)} tok/month · ${inf(lim.requests_per_minute)} req/min · ${lim.max_concurrent} at once · context ≤ ${inf(lim.max_num_ctx)} · output ≤ ${inf(lim.max_num_predict)} · ${lim.priority} priority · ${lim.allowed_models.join(', ') || 'all models'}${lim.allow_split ? ' · split mode' : ''}`],
              ['Token', h('code', { text: d.token_prefix })],
              ['Token expires', d.token_expires_at ? stamp(d.token_expires_at) : 'never'],
              ['Token rotated', stamp(d.token_rotated_at)],
              ['Client cert', d.client_cert ? `required (SHA-256 ${d.client_cert}…)` : 'none'],
              ['Model management', d.allow_model_management ? 'allowed' : 'blocked'],
              ['Notes', d.notes || '-'],
            ]),
          ),
          card('IP history', table(['IP', 'First seen', 'Last seen', 'Requests'], d.ip_history.slice().reverse().map((x) => ({ cells: [h('code', { text: x.ip }), stamp(x.first_seen), stamp(x.last_seen), num(x.count)] })), { empty: 'No requests yet' })),
        );
      },
      // Built once per opening, so a redraw never wipes what the owner is typing.
      limitsForm(d) {
        const lim = d.limits;
        const numbers = [
          ['tokens_per_day', 'Tokens per day', '0 = no limit'],
          ['tokens_per_month', 'Tokens per month', '0 = no limit'],
          ['requests_per_minute', 'Requests per minute', ''],
          ['max_concurrent', 'Requests at once', ''],
          ['max_num_ctx', 'Largest context', 'tokens'],
          ['max_num_predict', 'Longest answer', 'tokens'],
        ];
        const inputs = {};
        const field = (key, label, help, input) => h('div', { class: 'field' }, h('label', { for: 'lim-' + key, text: label }), input, help ? h('span', { class: 'help', text: help }) : null);
        const models = h('input', { type: 'text', id: 'lim-allowed_models', value: lim.allowed_models.join(', '), placeholder: 'all models' });
        const priority = h('select', { id: 'lim-priority' }, ['low', 'normal', 'high'].map((p) => h('option', { value: p, text: p, selected: p === lim.priority })));
        const split = h('input', { type: 'checkbox', checked: !!lim.allow_split });
        const mm = h('input', { type: 'checkbox', checked: d.allow_model_management });
        const custom = h('input', { type: 'number', min: '60', placeholder: 'seconds', disabled: true, 'aria-label': 'Custom expiry in seconds' });
        const expiry = h(
          'select',
          { id: 'lim-expiry', onchange: () => (custom.disabled = expiry.value !== 'custom') },
          [['', 'unchanged'], ['never', 'never'], ['1d', '1 day'], ['7d', '7 days'], ['30d', '30 days'], ['custom', 'custom…']].map(([v, t]) => h('option', { value: v, text: t })),
        );
        const save = async () => {
          const current = await gate('devices.show', { ref: this.id });
          const changes = {};
          for (const [key] of numbers) {
            const raw = inputs[key].value.trim();
            if (!/^\d+$/.test(raw)) return toast('Not saved', `${key.replace(/_/g, ' ')} must be a whole number`, 'bad');
            if (Number(raw) !== current.limits[key]) changes[key] = Number(raw);
          }
          const allowed = models.value.split(',').map((s) => s.trim()).filter(Boolean);
          if (allowed.join(',') !== current.limits.allowed_models.join(',')) changes.allowed_models = allowed;
          if (priority.value !== current.limits.priority) changes.priority = priority.value;
          if (split.checked !== !!current.limits.allow_split) changes.allow_split = split.checked;
          let exp = expiry.value || null;
          if (exp === 'custom') {
            if (!/^\d+$/.test(custom.value.trim())) return toast('Not saved', 'A custom expiry is a number of seconds', 'bad');
            exp = Number(custom.value.trim());
          }
          const steps = [];
          if (Object.keys(changes).length) steps.push(() => gate('devices.limits', { ref: this.id, ...changes }));
          if (exp !== null) steps.push(() => gate('devices.expiry', { ref: this.id, expiry: exp }));
          if (mm.checked !== current.allow_model_management) steps.push(() => gate('devices.model_management', { ref: this.id, allowed: mm.checked }));
          if (!steps.length) return toast('Nothing changed', null, 'info', 3000);
          for (const step of steps) if ((await act(step)) === null) return;
          toast('Saved', 'Live until restart; edit config.toml defaults to keep them for new devices.', 'ok', 5000);
          expiry.value = '';
          custom.disabled = true;
        };
        this.form.replaceChildren(
          cardHead(
            'Limits and access',
            btn('Save', save, { kind: 'primary', icon: 'check' }),
            h(
              'div',
              { class: 'form' },
              h('div', { class: 'form-2' }, numbers.map(([key, label, help]) => field(key, label, help, (inputs[key] = h('input', { type: 'number', min: '0', id: 'lim-' + key, value: String(lim[key]) }))))),
              field('allowed_models', 'Allowed models', 'Names, @hub or @split, comma separated; empty = all', models),
              h('div', { class: 'form-2' }, field('priority', 'Priority', '', priority), h('div', { class: 'field' }, h('span', { class: 'label', text: 'Token expiry (from now)' }), h('div', { class: 'row' }, expiry, custom))),
              h('label', { class: 'check' }, split, 'May use split mode (the helpers’ GPUs)'),
              h('label', { class: 'check' }, mm, 'Model management (pull, push, delete…)'),
            ),
          ),
        );
      },
    },
  };

  // Pair: a device (the gate), or a helper PC (the hub). Codes and links live only in this page's memory.
  const pairing = { device: null, deviceResult: null, helper: null };

  views.pair = {
    title: 'Pair',
    mount(root) {
      this.deviceSlot = h('section', { class: 'card' });
      this.helperSlot = h('section', { class: 'card' });
      this.drawn = { device: null, helper: null };
      root.replaceChildren(h('div', { class: 'stack' }, S.info.gate ? this.deviceSlot : null, S.info.hub ? this.helperSlot : null));
      if (route().extra === 'helper' && S.info.hub && !pairing.helper) this.openHelper();
    },
    async update() {
      if (S.info.gate) await this.updateDevice();
      if (S.info.hub) this.updateHelper();
    },
    async openDevice() {
      const r = await act(() => gate('pairing.open'));
      if (!r) return;
      r.total = r.expires_at - now();
      pairing.device = r;
      pairing.deviceResult = null;
      this.drawn.device = null;
      S.gate = await gate('dashboard'); // the last tick's copy predates this window
      this.update();
    },
    async updateDevice() {
      const mine = pairing.device, window = S.gate.pairing;
      if (mine && (!window || Math.abs(window.expires_at - mine.expires_at) > 1)) {
        let st = { state: 'gone' };
        try {
          st = await gate('pairing.status', { window_id: mine.window_id });
        } catch {
          /* gone */
        }
        if (st.state === 'open') return; // a stale dashboard; the next tick sees the window
        pairing.deviceResult =
          st.state === 'used' && st.device
            ? h('div', { class: 'success' }, icon('check', 22), h('div', null, h('strong', { text: `Paired: ${st.device.name}` }), h('div', { class: 'muted', text: `from ${st.device.last_ip || '?'}` })))
            : window
              ? warnings(['This window was replaced by another one (opened elsewhere, e.g. the CLI).'])
              : warnings([`The pairing window ${st.state === 'gone' ? 'closed' : st.state}.`]);
        pairing.device = null;
        this.drawn.device = null;
      }
      if (!pairing.device) {
        if (this.drawn.device !== 'closed' + !!window) {
          this.drawn.device = 'closed' + !!window;
          this.deviceSlot.replaceChildren(
            h('div', { class: 'card-head' }, h('h2', null, icon('phone', 18), 'Pair a device'), btn('Open a pairing window', () => this.openDevice(), { kind: 'primary', icon: 'link', disabled: S.gate.lockdown })),
            h('div', { class: 'stack' }, pairing.deviceResult, window ? warnings([`A pairing window opened elsewhere is open (${mmss(window.expires_at - now())} left).`]) : null, h('p', { class: 'muted', text: S.gate.lockdown ? 'Lift the lockdown to pair.' : 'A phone, laptop or browser gets a code, a QR code and a link. One device per window; it closes when used or after a few minutes.' })),
          );
        }
        return;
      }
      const left = mine.expires_at - now();
      if (this.drawn.device !== mine.window_id) {
        this.drawn.device = mine.window_id;
        this.timer = h('div');
        this.attempts = h('div');
        const qr = mine.qr_url ? await qrImage(mine.qr_url) : null;
        this.deviceSlot.replaceChildren(
          h('div', { class: 'card-head' }, h('h2', null, h('span', { class: 'dot ok live-dot' }), 'Pairing window open'), btn('Cancel window', () => act(() => gate('pairing.cancel', { window_id: mine.window_id }), 'Pairing window closed'), { kind: 'danger', icon: 'x' })),
          h(
            'div',
            { class: 'pair' },
            h(
              'div',
              { class: 'stack' },
              warnings(mine.warning ? [mine.warning] : []),
              mine.code ? h('div', { class: 'stack', style: { gap: '8px' } }, h('h3', { text: 'Code' }), h('div', null, h('span', { class: 'code', text: mine.code })), h('p', { class: 'muted' }, 'Type it at ', h('code', { text: mine.pair_url }))) : null,
              mine.link_url ? h('div', { class: 'stack', style: { gap: '8px' } }, h('h3', { text: 'Link' }), copyRow(mine.link_url)) : null,
              mine.fingerprint ? h('p', { class: 'hint' }, 'Certificate SHA-256 ', h('code', { text: pairs(mine.fingerprint) })) : null,
              this.timer,
              this.attempts,
            ),
            qr,
          ),
        );
      }
      // The reference's scrubber: time used on the left, the window's length on the right.
      this.timer.replaceChildren(bar(mine.total - left, mine.total, { key: 'pair-timer', level: left < 30 ? 'warn' : '', label: 'Time left in the pairing window' }), h('div', { class: 'scrub-times' }, h('span', { text: mmss(left) + ' left' }), h('span', { text: mmss(mine.total) })));
      this.attempts.replaceChildren(window && window.attempts ? h('p', { class: 'bad-t', text: `Wrong code attempts: ${window.attempts}` }) : '');
    },
    async openHelper() {
      const r = await act(() => hub('nodes.pair'));
      if (!r) return;
      r.total = r.expires_at - now();
      pairing.helper = r;
      this.drawn.helper = null;
      this.update();
    },
    async updateHelper() {
      const p = pairing.helper;
      if (p && p.expires_at <= now()) {
        pairing.helper = null;
        this.drawn.helper = null;
      }
      if (!pairing.helper) {
        if (this.drawn.helper !== 'closed') {
          this.drawn.helper = 'closed';
          const c = S.hub.control;
          this.helperSlot.replaceChildren(
            h('div', { class: 'card-head' }, h('h2', null, icon('server', 18), 'Add a helper PC'), btn('Get a helper code', () => this.openHelper(), { kind: 'primary', icon: 'plus', disabled: !c.enabled })),
            h('p', { class: 'muted', text: c.enabled ? 'A helper lends its GPU to this hub. You get a code, a link and a QR code that prove this hub’s key to the helper. One helper per code.' : controlText(c) }),
          );
        }
        return;
      }
      if (this.drawn.helper !== p.code) {
        this.drawn.helper = p.code;
        this.helperTimer = h('div');
        const qr = await qrImage(p.link);
        const command = `uo join ${p.code} --hub ${p.address}`;
        this.helperSlot.replaceChildren(
          h('div', { class: 'card-head' }, h('h2', null, h('span', { class: 'dot ok live-dot' }), 'Helper code ready'), btn('Cancel', async () => (await act(() => hub('nodes.pair_cancel'), 'Helper code cancelled')) && ((pairing.helper = null), (this.drawn.helper = null), this.update()), { kind: 'danger', icon: 'x' })),
          h(
            'div',
            { class: 'pair' },
            h(
              'div',
              { class: 'stack' },
              h('div', { class: 'stack', style: { gap: '8px' } }, h('h3', { text: 'Code' }), h('div', null, h('span', { class: 'code', text: p.code }))),
              h('div', { class: 'stack', style: { gap: '8px' } }, h('h3', { text: 'On the helper PC, run' }), copyRow(command)),
              h('div', { class: 'stack', style: { gap: '8px' } }, h('h3', { text: 'Or open this link there' }), copyRow(p.link)),
              p.remote_link ? h('div', { class: 'stack', style: { gap: '8px' } }, h('h3', { text: 'Outside the LAN (Tailscale)' }), copyRow(p.remote_link)) : null,
              h('p', { class: 'hint' }, 'Hub key ', h('code', { text: quads(p.fingerprint) })),
              this.helperTimer,
            ),
            qr,
          ),
        );
      }
      const left = p.expires_at - now();
      this.helperTimer.replaceChildren(bar(p.total - left, p.total, { key: 'helper-timer', level: left < 30 ? 'warn' : '', label: 'Time left for the helper code' }), h('div', { class: 'scrub-times' }, h('span', { text: mmss(left) + ' left' }), h('span', { text: mmss(p.total) })));
    },
  };

  // Activity: the hub's events, the gate's audit log and the server log.
  views.activity = {
    title: 'Activity',
    mode: null,
    filter: '',
    mount(root) {
      const modes = [S.info.hub && ['hub', 'Hub events'], S.info.gate && ['gate', 'Gate audit'], ['log', 'Server log']].filter(Boolean);
      if (!this.mode || !modes.some(([m]) => m === this.mode)) this.mode = modes[0][0];
      this.slot = h('div');
      this.drawnKey = null;
      const seg = h(
        'div',
        { class: 'seg', role: 'group', 'aria-label': 'Which log' },
        modes.map(([m, label]) => h('button', { type: 'button', 'aria-pressed': String(m === this.mode), text: label, onclick: (e) => ((this.mode = m), seg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b === e.target))), (this.drawnKey = null), this.update()) })),
      );
      root.replaceChildren(h('div', { class: 'stack' }, h('div', { class: 'spread' }, seg, searchBox('Filter, e.g. node_join, auth_failed, 192.168.', (v) => ((this.filter = v), (this.drawnKey = null), this.update()))), h('section', { class: 'card' }, this.slot)));
    },
    async update() {
      const needle = this.filter.toLowerCase();
      if (this.mode === 'log') {
        const lines = (await own('log')).filter((l) => !needle || l.toLowerCase().includes(needle));
        const key = 'log' + lines.length + (lines[lines.length - 1] || '');
        if (key === this.drawnKey) return;
        this.drawnKey = key;
        this.slot.replaceChildren(lines.length ? h('pre', { class: 'logbox', text: lines.join('\n') }) : empty('No log lines yet'));
        return;
      }
      const hubMode = this.mode === 'hub';
      const entries = hubMode ? await hub('events.list', { limit: 1000 }) : await gate('audit.list', { limit: 1000 });
      const key = this.mode + entries.length + (entries.length ? entries[entries.length - 1].seq : '');
      if (key === this.drawnKey) return;
      this.drawnKey = key;
      const rows = [];
      for (const e of entries.slice().reverse()) {
        if (hubMode) {
          const detail = detailText(e, ['seq', 'ts', 'kind']);
          if (needle && !`${e.kind} ${detail}`.toLowerCase().includes(needle)) continue;
          rows.push({ cls: ALERT.has(e.kind) ? 'alert' : WARN.has(e.kind) ? 'warnrow' : '', cells: [stamp(e.ts), e.kind, detail] });
        } else {
          const detail = detailText(e.detail || {}, []);
          if (needle && !`${e.event} ${e.ip} ${e.device_id} ${detail}`.toLowerCase().includes(needle)) continue;
          const bad = ['auth_failed', 'helper_auth_failed', 'pairing_failed', 'pairing_destroyed'].includes(e.event) || e.event.includes('lockdown');
          rows.push({ cls: bad ? 'alert' : '', cells: [stamp(e.ts), e.event, h('code', { text: e.ip || '' }), h('code', { text: (e.device_id || '').slice(0, 8) }), detail] });
        }
      }
      this.slot.replaceChildren(table(hubMode ? ['Time', 'Event', 'Detail'] : ['Time', 'Event', 'IP', 'Device', 'Detail'], rows, { empty: needle ? 'Nothing matches the filter' : 'Nothing logged yet', cls: hubMode ? ['nowrap', 'kind', 'wrap'] : ['nowrap', 'kind', null, null, 'wrap'] }));
    },
  };

  // Security: lockdown and bans.
  views.security = {
    title: 'Security',
    mount(root) {
      this.lock = h('div');
      this.slot = h('div');
      const ip = h('input', { type: 'text', placeholder: '203.0.113.7', 'aria-label': 'IP address to ban' });
      const ban = () => {
        const v = ip.value.trim();
        if (!v) return;
        act(() => gate('bans.add', { ip: v }), `Banned ${v}`).then((r) => r && (ip.value = ''));
      };
      ip.addEventListener('keydown', (e) => e.key === 'Enter' && ban());
      root.replaceChildren(
        h(
          'div',
          { class: 'stack' },
          this.lock,
          cardHead('Banned clients', S.info.gate ? h('div', { class: 'row' }, h('div', { style: { width: '220px' } }, ip), btn('Ban until lifted', ban, { kind: 'danger' })) : null, this.slot),
        ),
      );
    },
    async update() {
      if (S.info.gate) {
        const on = S.gate.lockdown;
        if (this.lockState !== on) {
          this.lockState = on;
          this.lock.replaceChildren(
            h(
              'section',
              { class: 'card lock-card' + (on ? ' on' : '') },
              h('div', { class: 'stack', style: { gap: '6px', flex: '1 1 320px' } }, h('h2', null, icon(on ? 'lock' : 'unlock', 20), on ? 'Lockdown is ON' : 'Lockdown is off'), h('p', { class: 'muted', text: on ? 'Every remote device is rejected and helpers don’t lend. Paired devices and helpers are kept.' : 'One switch rejects every remote device, cuts their streams, closes pairing and pauses lending from every helper. Devices and helpers are kept.' })),
              on ? btn('Lift lockdown', () => toggleLockdown(), { kind: 'white', icon: 'unlock' }) : btn('Turn on lockdown', () => toggleLockdown(), { kind: 'solid-danger', icon: 'lock' }),
            ),
          );
        }
        const bans = (await gate('bans.list')).sort((a, b) => b.created_at - a.created_at);
        this.slot.replaceChildren(table(['Client', 'Until', 'Kind', 'Reason', ''], bans.map((b) => ({ cells: [h('code', { text: b.key }), b.until === null ? 'until lifted' : stamp(b.until), b.manual ? 'manual' : `automatic (strike ${b.strikes})`, b.reason, btn('Lift', async () => (await confirmBox('Lift ban', `Lift the ban on ${b.key}?`, { danger: false, ok: 'Lift' })) && act(() => gate('bans.remove', { ip: b.key }), `Lifted the ban on ${b.key}`), { kind: 'small' })] })), { empty: 'Nobody is banned', cls: [null, 'nowrap', null, 'wrap'] }));
      } else {
        const bans = Object.entries(S.hub.control.bans || {});
        this.slot.replaceChildren(table(['IP', 'Time left', ''], bans.map(([ip, left]) => ({ cells: [h('code', { text: ip }), left === null ? 'until lifted' : `${left}s`, btn('Lift', () => act(() => hub('bans.lift', { ip }), `Lifted the ban on ${ip}`), { kind: 'small' })] })), { empty: 'Nobody is banned' }));
      }
    },
  };

  async function toggleLockdown() {
    if (S.gate.lockdown) {
      if (await confirmBox('Lift lockdown', 'Lift the lockdown and accept remote traffic again?', { danger: false, ok: 'Lift lockdown' })) act(() => gate('lockdown.set', { on: false }), 'Lockdown lifted');
    } else if (await confirmBox('LOCKDOWN', 'Reject every remote device, cut their streams, close pairing and pause lending from every helper?\n\nDevices and helpers are kept.', { ok: 'Lock down' })) {
      act(() => gate('lockdown.set', { on: true }), 'Lockdown is on');
    }
  }

  // Settings: the gate's runtime settings (until restart; config.toml keeps them).
  views.settings = {
    title: 'Settings',
    async mount(root) {
      this.slot = h('div');
      root.replaceChildren(
        h(
          'div',
          { class: 'stack' },
          cardHead('Remote access', null, h('p', { class: 'hint', style: { marginBottom: '8px' }, text: 'Changes last until UltraOllama restarts: edit config.toml to keep them. limits.* are the defaults for devices paired from now on; change a paired device’s limits on its page.' }), this.slot),
          card('This page', h('p', { class: 'muted' }, 'It runs on this PC only (127.0.0.1) and never on the network. Open it again with ', h('code', { text: 'uo gui' }), '; the link changes every time UltraOllama starts.')),
        ),
      );
      await this.load();
    },
    update() {},
    async load() {
      const settings = await gate('settings.get');
      this.slot.replaceChildren(
        ...Object.entries(settings).map(([key, value]) => {
          const isBool = typeof value === 'boolean';
          const input = isBool ? h('input', { type: 'checkbox', checked: value, id: 'set-' + key }) : h('input', { type: typeof value === 'number' ? 'number' : 'text', value: String(value), id: 'set-' + key });
          const save = async () => {
            const v = isBool ? input.checked : typeof value === 'number' ? Number(input.value) : input.value;
            if ((await act(() => gate('settings.set', { key, value: v }), `${key} = ${v} (until restart)`)) !== null) this.load();
          };
          if (!isBool) input.addEventListener('keydown', (e) => e.key === 'Enter' && save());
          return h('div', { class: 'setting' }, h('label', { class: 'key', for: 'set-' + key, text: key }), isBool ? h('label', { class: 'check' }, input, value ? 'on' : 'off') : input, btn('Save', save, { kind: 'small' }));
        }),
      );
    },
  };

  // ----- navigation ---------------------------------------------------------------------------

  const NAV = [
    ['overview', 'Overview', 'overview', null],
    ['helpers', 'Helpers', 'server', 'hub'],
    ['models', 'Models', 'box', 'hub'],
    ['devices', 'Devices', 'phone', 'gate'],
    ['pair', 'Pair', 'link', null],
    ['activity', 'Activity', 'activity', null],
    ['security', 'Security', 'shield', null],
    ['settings', 'Settings', 'sliders', 'gate'],
  ];
  const available = () => NAV.filter(([, , , needs]) => !needs || S.info[needs]);

  function route() {
    const [, view = 'overview', id = null] = location.hash.split('/').map(decodeURIComponent);
    const [name, extra] = view.split('?');
    return { view: available().some(([v]) => v === name) ? name : 'overview', id, extra };
  }

  function go(view, id = null, extra = null) {
    location.hash = '#/' + view + (extra ? '?' + extra : '') + (id ? '/' + encodeURIComponent(id) : '');
  }

  let current = null;

  async function onRoute() {
    const r = route();
    if (!current || current.name !== r.view || r.extra) {
      barCache = new Map();
      current = { name: r.view, view: views[r.view] };
      $('#title').textContent = current.view.title;
      document.title = `${current.view.title} · UltraOllama`;
      $('#nav').querySelectorAll('a').forEach((a) => (a.dataset.view === r.view ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
      const root = $('#view');
      root.replaceChildren();
      try {
        await current.view.mount(root);
      } catch (e) {
        if (e.status === 401) return signedOut();
        root.replaceChildren(card(null, h('p', { class: 'bad-t', text: e.message })));
      }
    }
    await drawerFor(r);
    tick(true);
  }

  // The detail drawer (a helper, a model, a device).
  let drawerState = null;
  async function drawerFor(r) {
    const d = $('#drawer');
    const kind = r.id && current.view.drawer ? r.view : null;
    if (!kind) {
      drawerState = null;
      if (d.open) d.close();
      return;
    }
    if (drawerState && drawerState.view === kind && drawerState.id === r.id) return;
    const actions = h('div', { class: 'actions' });
    const body = h('div', { class: 'drawer-body' });
    d.replaceChildren(
      h('div', { class: 'drawer-head' }, h('h2', { id: 'drawer-title', text: r.id }), h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'Close', onclick: () => d.close() }, icon('x', 20))),
      h('div', { class: 'drawer-body', style: { paddingBottom: '0' } }, actions),
      body,
    );
    drawerState = { view: kind, id: r.id, ctl: current.view.drawer };
    if (!d.open) d.showModal();
    try {
      await drawerState.ctl.open(r.id, body, actions);
    } catch (e) {
      if (e.status === 401) return signedOut();
      body.replaceChildren(h('p', { class: 'bad-t', text: e.message }));
    }
  }

  $('#drawer').addEventListener('close', () => {
    if (drawerState) {
      drawerState = null;
      go(current.name);
    }
  });
  $('#drawer').addEventListener('click', (e) => e.target === $('#drawer') && $('#drawer').close()); // the backdrop

  // ----- the loop -----------------------------------------------------------------------------

  let busy = false;
  let lastTick = 0;

  async function tick(force = false) {
    if (busy || (!force && document.hidden)) return;
    busy = true;
    lastTick = Date.now();
    try {
      const [st, gd] = await Promise.all([S.info.hub ? hub('status') : null, S.info.gate ? gate('dashboard') : null]);
      S.hub = st;
      S.gate = gd;
      sample();
      setOnline(true);
      chrome();
      notify();
      if (current) await current.view.update();
      if (drawerState && $('#drawer').open && !$('#dialog').open) await drawerState.ctl.update();
    } catch (e) {
      if (e.status === 401) return signedOut();
      if (e.status === 0) setOnline(false);
      else console.warn(e);
    } finally {
      busy = false;
    }
  }

  function setOnline(on) {
    if (S.online === on) return;
    S.online = on;
    if (!on) toast('UltraOllama stopped answering', 'This page reconnects when it runs again.', 'bad', 10000);
    else toast('Connected again', null, 'ok', 3000);
  }

  function chrome() {
    const gd = S.gate;
    const banner = $('#banner');
    if (gd && gd.lockdown) {
      if (!banner.firstChild) banner.replaceChildren(h('div', { class: 'banner', role: 'alert' }, h('div', { class: 'row' }, icon('lock', 20), 'LOCKDOWN: every remote device is rejected and helpers don’t lend.'), btn('Lift lockdown', () => toggleLockdown(), { kind: 'white small', icon: 'unlock' })));
    } else banner.replaceChildren();
    const actions = [];
    if (gd) actions.push(gd.lockdown ? btn('Lift lockdown', () => toggleLockdown(), { kind: 'white', icon: 'unlock' }) : btn('Lockdown', () => toggleLockdown(), { kind: 'danger', icon: 'lock' }));
    if (current && current.name !== 'pair') actions.push(btn('Pair', () => go('pair'), { kind: 'primary', icon: 'link' }));
    const key = actions.map((b) => b.textContent).join('|');
    if ($('#top-actions').dataset.key !== key) {
      $('#top-actions').dataset.key = key;
      $('#top-actions').replaceChildren(...actions);
    }
    const version = S.hub ? S.hub.version : '';
    $('#side-foot').replaceChildren(
      h('div', { class: 'conn' }, h('span', { class: 'dot ' + (S.online ? 'ok live-dot' : 'bad') }), S.online ? 'Live' : 'Not answering'),
      h('div', { class: 'faint', text: [version && 'v' + version, S.info.hub && 'hub', S.info.gate && 'gate'].filter(Boolean).join(' · ') }),
    );
  }

  // Toasts for what the owner should notice now (the TUIs' notifications).
  const HUB_TOASTS = { node_join: 'Helper joined', node_leave: 'Helper left', ip_banned: 'IP banned', node_incompatible: 'Incompatible helper' };
  async function notify() {
    if (S.hub) {
      const events = S.hub.events || [];
      const last = events.length ? events[events.length - 1].seq : 0;
      if (S.seenHub !== null) {
        for (const e of events.filter((x) => x.seq > S.seenHub).slice(-5)) {
          if (!HUB_TOASTS[e.kind]) continue;
          const who = e.name || e.ip || '';
          const body = e.kind === 'node_join' ? `${who} (${e.ip || ''})` : e.kind === 'ip_banned' ? `${e.ip} after repeated failed logins` : `${who}: ${e.reason || ''}`;
          toast(HUB_TOASTS[e.kind], body, e.kind === 'node_join' ? 'ok' : 'warn', 8000);
        }
      }
      S.seenHub = Math.max(S.seenHub || 0, last);
    }
    if (S.gate) {
      const entries = await gate('audit.list', { limit: 10 }).catch(() => []);
      const last = entries.length ? entries[entries.length - 1].seq : 0;
      if (S.seenAudit !== null) {
        for (const e of entries.filter((x) => x.seq > S.seenAudit)) {
          if (e.device_id && !S.names.has(e.device_id)) {
            const d = await gate('devices.show', { ref: e.device_id }).catch(() => null);
            if (d) S.names.set(d.id, d.name);
          }
          const name = S.names.get(e.device_id) || short(e.device_id);
          if (e.event === 'pairing_succeeded') toast('New device paired', name, 'ok', 8000);
          else if (e.event === 'device_new_ip') toast('New IP', `${name} connected from ${e.ip}`, 'warn', 8000);
          else if (e.event === 'ban_auto') toast('Auto-ban', `${(e.detail && e.detail.reason) || ''}: ${e.ip}`, 'warn', 8000);
          else if (e.event === 'pairing_destroyed') toast('Pairing window destroyed', 'Too many wrong attempts', 'bad', 10000);
        }
      }
      S.seenAudit = Math.max(S.seenAudit || 0, last);
    }
  }

  // ----- start --------------------------------------------------------------------------------

  function screen(title, ...kids) {
    $('.shell').replaceWith(h('div', { class: 'gate-screen' }, h('section', { class: 'card' }, h('div', { class: 'brand' }, h('img', { src: '/favicon.svg', alt: '', width: 32, height: 32 }), h('span', { text: 'UltraOllama' })), h('h1', { text: title }), kids)));
  }

  let stopped = false;
  function signedOut() {
    if (stopped) return;
    stopped = true;
    try {
      sessionStorage.removeItem('uo.k');
    } catch {
      /* nothing stored */
    }
    screen('Open this page with uo gui', h('p', { class: 'muted' }, 'The admin page needs the link that ', h('code', { text: 'uo gui' }), ' opens. It changes every time UltraOllama starts, so an old tab or bookmark stops working.'), copyRow('uo gui'));
  }

  function keys(e) {
    if (e.ctrlKey || e.metaKey || e.altKey || $('#dialog').open) return;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if (e.key === '/' && !typing) {
      const box = $('#view input[type="search"]');
      if (box) {
        e.preventDefault();
        box.focus();
      }
      return;
    }
    if (typing || $('#drawer').open) return;
    const n = Number(e.key);
    const items = available();
    if (n >= 1 && n <= items.length) go(items[n - 1][0]);
  }

  async function start() {
    if (!token) return signedOut();
    try {
      S.info = await own('info');
      S.warnings = await own('warnings');
    } catch (e) {
      if (e.status === 401) return signedOut();
      return screen('UltraOllama isn’t answering', h('p', { class: 'muted' }, 'Start it with ', h('code', { text: 'uo serve' }), ', then open this page with ', h('code', { text: 'uo gui' }), '.'));
    }
    $('#nav').replaceChildren(...available().map(([view, label, iconName], i) => h('a', { class: 'nav-item', href: '#/' + view, 'data-view': view }, icon(iconName, 19), h('span', { text: label }), h('span', { class: 'nav-key', text: String(i + 1) }))));
    window.addEventListener('hashchange', onRoute);
    document.addEventListener('keydown', keys);
    document.addEventListener('visibilitychange', () => !document.hidden && tick(true));
    await onRoute();
    setInterval(() => Date.now() - lastTick >= 900 && tick(), 250);
  }

  start();
})();
