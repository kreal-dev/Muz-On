'use strict'
const TOKEN = location.hash.slice(1)
const $ = s => document.querySelector(s)
const PAGE = 100

const ICONS = {
  phone: '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M11 18h2"/>', folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  computer: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', plus: '<path d="M12 5v14M5 12h14"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  gear: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>', down: '<path d="M6 9l6 6 6-6"/>',
  note: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>', heart: '<path d="M12 20s-7.5-4.6-9-9.3C2 7.300 4.200 4.500 7.300 4.500c2 0 3.700 1.100 4.700 2.900 1-1.800 2.700-2.900 4.700-2.900 3.100 0 5.300 2.800 4.300 6.200C19.500 15.400 12 20 12 20z"/>',
  list: '<path d="M4 6h16M4 12h10M4 18h7M17 13v7l4-3.500z"/>', refresh: '<path d="M20 11a8 8 0 1 0-2.300 6.300M20 5v6h-6"/>', search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.500-4.500"/>',
  check: '<path d="M5 12.500l4.500 4.500L19 7.500"/>', eyeoff: '<path d="M4 4l16 16M9.500 5.500A9.500 9.500 0 0 1 12 5c6 0 9 7 9 7a14 14 0 0 1-2.500 3.500M6.500 7A14 14 0 0 0 3 12s3 7 9 7a9 9 0 0 0 4-1"/>', eye: '<path d="M3 12s3-7 9-7 9 7 9 7-3 7-9 7-9-7-9-7z"/><circle cx="12" cy="12" r="2.500"/>',
  alert: '<path d="M12 4L2.500 20h19zM12 10v4M12 17v.01"/>', right: '<path d="M4 12h15M13 6l6 6-6 6"/>', left: '<path d="M20 12H5M11 6l-6 6 6 6"/>',
}
const icon = (name, cls = '') => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
const size = b => {
  const units = lang === 'ru' ? ['КБ', 'МБ', 'ГБ'] : ['KB', 'MB', 'GB']
  let n = b / 1000, i = 0
  while (n >= 999.5 && i < 2) { n /= 1000; i++ }
  return n.toLocaleString(lang, { maximumFractionDigits: n < 10 && i ? 1 : 0 }) + ' ' + units[i]
}
const when = t => {
  const d = new Date(t * 1000), today = new Date().toDateString() === d.toDateString()
  return d.toLocaleString(lang, today ? { hour: '2-digit', minute: '2-digit' } : { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })
}

async function api(name, args = {}) {
  const r = await fetch('/api/' + name, { method: 'POST', headers: { 'X-Token': TOKEN }, body: JSON.stringify(args) })
  const j = await r.json()
  if (!j.ok) throw Object.assign(new Error(j.error), { code: j.error, detail: j.detail })
  return j.result
}
const words = e => (e.code ? T('e.' + e.code) : T('e.unexpected'))

let S = null // the state from the program
let plan = null
let device = null // the one chosen on the left
let picked = new Set()
let open = {} // groups and playlists opened or closed by hand
let more = {} // how many rows of a group are shown
let query = ''
let seen = -1
let started = false
let finished = null // the job whose result is on screen

// ---- Devices

const all = () => S.devices
const current = () => all().find(d => d.id === device)
const computerName = () => T(S.computer.platform === 'darwin' ? 'mac' : 'pc')

function drawDevices() {
  const row = d => {
    const state = d.state === 'device' ? [d.folder ? T('folder') : T(d.wifi ? 'wifi' : 'usb'), d.battery != null ? d.battery + '%' : ''].filter(Boolean).join(' · ')
      : T(d.state === 'unauthorized' ? 'unauthorized' : 'offline')
    return `<div class="slot"><button class="device ${d.id === device ? 'on' : ''} ${d.state === 'device' ? '' : 'off'}" data-device="${esc(d.id)}" aria-pressed="${d.id === device}" title="${esc(d.folder || d.id)}">
      <span class="pic">${icon(d.folder ? 'folder' : 'phone')}</span><span><b class="cut">${esc(d.name)}</b><small class="cut">${esc(state)}</small></span></button>
      ${d.folder ? `<button class="x" data-forget="${esc(d.folder)}" title="${T('forget')}" aria-label="${T('forget')}">${icon('x')}</button>` : d.wifi ? `<button class="x" data-disconnect="${esc(d.id)}" title="${T('disconnect')}" aria-label="${T('disconnect')}">${icon('x')}</button>` : ''}</div>`
  }
  const near = S.nearby.map(n => `<button class="device" data-connect="${esc(n.address)}"><span class="pic">${icon('phone')}</span><span><b class="cut">${esc(n.address)}</b><small>${T('connect')}</small></span></button>`).join('')
  put('#devices', `<div class="label">${T('phones')}</div>${all().map(row).join('')}<button class="add" data-do="add">${icon('plus')}${T('add')}</button>${near ? `<div class="label">${T('nearby')}</div>${near}` : ''}`)
  put('[data-do=history]', icon('clock') + T('history'))
  put('[data-do=settings]', icon('gear') + T('settings'))
}

// Touches the page only when something changed, so hover, focus and scrolling stay as they are.
const drawn = new Map()
function put(selector, html) {
  const el = $(selector)
  if (drawn.get(selector) === html) return false
  drawn.set(selector, html)
  const focus = document.activeElement && el.contains(document.activeElement) ? document.activeElement : null
  const mark = focus && [...focus.attributes].find(a => a.name.startsWith('data-'))
  el.innerHTML = html
  if (mark) el.querySelector(`[${mark.name}="${CSS.escape(mark.value)}"]`)?.focus({ preventScroll: true })
  return true
}

// ---- The comparison

const LIB = 'library'
const has = i => picked.has(i.id)
const needsLibrary = () => plan.items.some(i => i.dir === 'computer' && i.kind !== 'song' && has(i))
const libraryOn = () => !!plan.library && (picked.has(LIB) || needsLibrary())

function groups(dir) {
  const of = (kind, group) => plan.items.filter(i => i.dir === dir && i.kind === kind && (!group || i.group === group))
  const win = S.computer.platform === 'win32'
  const list = dir === 'phone' ? [
    { id: 'new', name: 'gNew', items: of('song', 'new') },
    { id: 'library', name: 'gLibrary', library: true, items: [...of('heart'), ...of('playlist')] },
    { id: 'changed', name: 'gChanged', why: 'wChanged', items: of('song', 'changed'), shut: true },
    { id: 'twin', name: 'gTwin', why: 'wTwin', items: of('song', 'twin'), shut: true },
    { id: 'hidden', name: 'gHidden', why: 'wHidden', items: of('song', 'hidden'), shut: true },
  ] : [
    { id: 'hearts', name: 'gHearts', items: of('heart'), why: !S.computer.canHeart && (win && S.computer.canApply ? 'wHeartsWin' : 'wReadonly') },
    { id: 'lists', name: 'gLists', items: of('playlist'), why: !S.computer.canApply && 'wReadonly' },
    { id: 'only', name: 'gOnly', why: S.computer.canApply ? 'wOnly' : 'wOnlyFolder', items: of('song', 'new') },
    { id: 'removed', name: 'gRemoved', why: 'wRemoved', items: of('song', 'removed'), shut: true },
    { id: 'twin', name: 'gTwin', why: 'wTwin', items: of('song', 'twin'), shut: true },
    { id: 'hidden', name: 'gHidden', why: 'wHidden', items: of('song', 'hidden'), shut: true },
  ]
  return list.map(g => ({ ...g, key: dir + '.' + g.id })).filter(g => g.items.length || (g.library && plan.library && (plan.library.differs || plan.first)))
}

const art = i => `<span class="art">${icon(i.kind === 'playlist' ? 'list' : 'note')}${i.art ? `<img loading="lazy" alt="" src="/art?n=${i.art}&v=${seen}&t=${TOKEN}">` : ''}</span>`
const found = i => !query || (i.title + ' ' + i.artist + ' ' + i.album).toLowerCase().normalize('NFC').includes(query)

function row(i, free) {
  const box = free ? '<span class="gap"></span>' : `<input type="checkbox" data-item="${esc(i.id)}" ${has(i) ? 'checked' : ''} ${i.locked ? 'disabled' : ''}>`
  const tag = free ? 'div' : 'label'
  if (i.kind === 'playlist') {
    const counts = [i.added && `<span class="plus">+${i.added}</span>`, i.removed && i.what !== 'deleted' && `<span class="minus">−${i.removed}</span>`].filter(Boolean).join(' ')
    const about = [i.what === 'new' && T('lNew'), i.what === 'deleted' && T(i.dir === 'phone' ? 'lDeleted' : 'lWillDelete'), i.was && T('lRenamed', { was: i.was }), i.moved && T('lMoved'), i.both && T('lBoth'), i.smart && T('smart')].filter(Boolean).join(' · ')
    const names = i.what === 'deleted' ? [] : [...i.addedNames.map(n => ['+', n]), ...i.removedNames.map(n => ['−', n])]
    const on = open[i.id]
    return `<${tag} class="row">${box}${art(i)}<span class="text"><b class="cut">${esc(i.title)}</b><small class="cut">${esc(about)}</small></span><span class="end">${counts}</span>
      ${names.length ? `<button class="hide" style="opacity:1" data-open="${esc(i.id)}" aria-expanded="${!!on}" aria-label="${esc(i.title)}">${icon('down')}</button>` : ''}</${tag}>
      ${on ? `<div class="names">${names.map(([s, n]) => `<div class="cut"><span class="${s === '+' ? 'plus' : 'minus'}">${s}</span> ${esc([n.artist, n.title].filter(Boolean).join(' — '))}</div>`).join('')}</div>` : ''}`
  }
  const end = i.kind === 'heart' ? `<span class="heart ${i.heart ? '' : 'off'}" title="${T(i.heart ? 'liked' : 'unliked')}">${icon('heart')}</span>` : `<span class="end">${size(i.size)}</span>`
  const sub = i.why === 'not_in_library' ? T('notInLibrary') : i.kind === 'heart' && !i.heart ? [i.artist, T('unliked')].filter(Boolean).join(' · ') : i.artist
  const hide = i.kind === 'song' ? `<button class="hide" data-hide="${esc(i.id)}" title="${T(i.group === 'hidden' ? 'unhide' : 'hide')}" aria-label="${T(i.group === 'hidden' ? 'unhide' : 'hide')}">${icon(i.group === 'hidden' ? 'eye' : 'eyeoff')}</button>` : ''
  return `<${tag} class="row" title="${esc(i.rel)}">${box}${art(i)}<span class="text"><b class="cut">${esc(i.title)}</b><small class="cut">${esc(sub)}</small></span>${hide}${end}</${tag}>`
}

function rows(g, items, free) {
  const n = more[g.key] || PAGE
  return items.slice(0, n).map(i => row(i, free)).join('') + (items.length > n ? `<button class="more" data-more="${g.key}">${T('showAll', { n: items.length - n })}</button>` : '')
}

function group(g) {
  const items = g.items.filter(found)
  if (query && !items.length) return ''
  const shown = query ? true : open[g.key] ?? !g.shut
  let box, body, why = g.why ? T(g.why) : ''
  if (g.library) {
    const forced = needsLibrary()
    box = `<input type="checkbox" data-library ${libraryOn() ? 'checked' : ''} ${forced ? 'disabled' : ''} aria-label="${T(g.name)}">`
    why = T(forced ? 'wLibraryForced' : 'wLibrary')
    const facts = plan.first ? [T('firstLibrary', { songs: T('songs', { n: S.computer.songs }), lists: T('lists', { n: S.computer.playlists }) })]
      : [plan.added && T('addedLib', { n: plan.added }), plan.removed && T('removedLib', { n: plan.removed }), plan.edited && T('edited', { n: plan.edited }), !plan.library.matters && T('onlyPlays')].filter(Boolean)
    const part = (kind, name) => { const l = items.filter(i => i.kind === kind); return l.length ? `<div class="sub">${T(name)}</div>${rows({ key: g.key + kind }, l, true)}` : '' }
    body = facts.map(f => `<div class="why">${f}</div>`).join('') + part('heart', 'sHearts') + part('playlist', 'sLists')
  } else {
    const can = g.items.filter(i => !i.locked), on = can.filter(has).length
    box = `<input type="checkbox" data-group="${g.key}" ${on && on === can.length ? 'checked' : ''} ${on && on < can.length ? 'data-some' : ''} ${can.length ? '' : 'disabled'} aria-label="${T(g.name)}">`
    body = rows(g, items)
  }
  return `<section class="group"><div class="gh">${box}<button class="name" data-open="${g.key}" aria-expanded="${shown}"><span class="cut">${T(g.name)}</span>${g.items.length ? `<span class="n">${g.items.length.toLocaleString(lang)}</span>` : ''}${icon('down', 'turn')}</button></div>
    ${shown ? (why ? `<div class="why">${why}</div>` : '') + body : ''}</section>`
}

function column(dir) {
  const list = groups(dir)
  const real = list.filter(g => !['twin', 'hidden'].includes(g.id))
  const count = kind => real.flatMap(g => g.items).filter(i => i.kind === kind).length
  const text = [['song', 'songs'], ['heart', 'hearts'], ['playlist', 'lists']].map(([k, w]) => count(k) && T(w, { n: count(k) })).filter(Boolean).join(' · ') || T('nothing')
  const pics = [...new Set(real.flatMap(g => g.items).filter(i => i.art))].slice(0, 3).map(i => `<img alt="" src="/art?n=${i.art}&v=${seen}&t=${TOKEN}">`).join('')
  const name = dir === 'phone' ? T('toPhone', { name: esc(current()?.name || '') }) : T('toComputer', { name: computerName() })
  const calm = real.length || query ? '' : `<div class="calm">${icon('check')}<b>${T('nothing')}</b><span>${T(dir === 'phone' ? 'nothingPhone' : 'nothingComputer')}</span></div>`
  return `<section class="column"><div class="tile ${dir}"><div class="head">${icon(dir === 'phone' ? 'phone' : 'computer')}<h3 class="cut">${name}</h3></div><p>${text}</p><div class="covers">${pics}</div></div><div class="list" data-list="${dir}">${calm}${list.map(group).join('')}</div></section>`
}

function drawPlan() {
  const d = current()
  const notes = [d && !d.folder && !d.app && d.state === 'device' && S.computer.kind && T('noApp'), plan.missing && T('missing', { n: plan.missing })].filter(Boolean)
  const about = [T('checked', { t: when(plan.time) }), S.computer.kind && T('libraryFrom', { t: when(S.computer.time) }), plan.free != null && T('free', { x: size(plan.free) })].filter(Boolean).join(' · ')
  const at = [...document.querySelectorAll('[data-list]')].map(l => [l.dataset.list, l.scrollTop])
  const changed = put('#view', `<div class="top"><div class="grow"><h2 class="cut">${esc(d?.name || '')}</h2><p class="cut">${about}</p></div>
    <label class="search">${icon('search')}<input id="q" placeholder="${T('search')}" aria-label="${T('search')}" value="${esc(query)}" data-q="1"></label>
    <button class="pill" data-do="compare">${icon('refresh')}${T('again')}</button></div>
    ${notes.map(n => `<div class="note">${icon('alert')}<span>${n}</span></div>`).join('')}
    <div class="columns">${column('phone')}${column('computer')}</div>`)
  if (!changed) return
  at.forEach(([id, top]) => { const l = $(`[data-list=${id}]`); if (l) l.scrollTop = top })
  document.querySelectorAll('[data-some]').forEach(b => { b.indeterminate = true })
  const q = $('#q')
  if (document.activeElement === q) q.setSelectionRange(query.length, query.length)
}

function chosen() {
  const on = plan.items.filter(i => has(i) && !i.locked)
  const n = (kind, dir) => on.filter(i => i.kind === kind && i.dir === dir)
  const part = (dir, name) => {
    const songs = n('song', dir)
    const bits = [songs.length && `${T('songs', { n: songs.length })} (${size(songs.reduce((a, i) => a + i.size, 0))})`]
    if (dir === 'computer') bits.push(n('heart', dir).length && T('hearts', { n: n('heart', dir).length }), n('playlist', dir).length && T('lists', { n: n('playlist', dir).length }))
    else if (libraryOn()) bits.push(T('onlyLibrary').toLowerCase())
    const text = bits.filter(Boolean).join(', ')
    return text && `${name}: ${text}`
  }
  return [part('phone', T('toPhone', { name: current()?.name || '' })), part('computer', T('toComputer', { name: computerName() }))].filter(Boolean)
}

function drawBar() {
  const job = S.job
  const bar = $('#bar')
  if (job && job.kind === 'apply' && !job.result) {
    bar.hidden = false
    const share = job.allBytes ? job.bytes / job.allBytes : 0
    put('#bar', `<div class="grow"><b class="cut">${T('step.' + job.step)}${job.total && job.allBytes ? ' · ' + T('of', { a: Math.min(job.done + 1, job.total), b: job.total }) : ''}</b><small class="cut">${esc(stopping ? T('stopping') : job.name) || '&nbsp;'}</small>
      <div class="track ${job.allBytes ? '' : 'wait'}"><i style="${job.allBytes ? `transform:scaleX(${share.toFixed(3)})` : ''}"></i></div></div><button class="go ghost" data-do="cancel" ${stopping ? 'disabled' : ''}>${T('cancel')}</button>`)
  } else if (plan && !finished && (!job || job.result)) {
    bar.hidden = false
    const lines = chosen()
    put('#bar', `<div class="grow"><b>${T(lines.length ? 'chosen' : 'nothingChosen')}</b>${lines.map(l => `<small class="cut">${esc(l)}</small>`).join('')}</div><button class="go" data-do="apply" ${lines.length ? '' : 'disabled'}>${T('apply')}</button>`)
  } else bar.hidden = true
}
let stopping = false
let slowSince = 0 // when reading the library began: a question from macOS holds it up

// ---- Other screens

const center = (badge, pic, title, text, rest = '') => `<div class="center"><div class="badge ${badge}">${icon(pic)}</div><h2>${title}</h2>${text ? `<p>${text}</p>` : ''}${rest}</div>`
const button = (act, text, main) => `<button class="pill ${main ? 'main' : ''}" data-do="${act}">${text}</button>`

function drawReport(job) {
  const r = job.report
  const bad = r && (r.failed.length || r.notes.length)
  const title = T(job.result === 'cancelled' ? 'stopped' : job.result === 'failed' ? 'error' : bad ? 'partly' : 'done')
  const f = r ? r.done : {}
  const fact = (n, w, where) => (n ? `<div><span class="big">${n.toLocaleString(lang)}</span>${T(w, { n })} ${T(where)}</div>` : '')
  const facts = fact(f.songsToPhone, 'songsN', 'fPhone') + fact(f.songsToComputer, 'songsN', 'fComputer') + fact(f.hearts, 'heartsN', 'fMusic') + fact(f.playlists, 'listsN', 'fMusic') + (f.library ? `<div><span class="big">${icon('check')}</span>${T('fLibrary')} ${T('fLibraryText')}</div>` : '')
  const warn = r && r.failed.length ? `<div class="warn"><b>${icon('alert')}${T('failed')}: ${r.failed.length}</b>${r.failed.slice(0, 8).map(x => `<div>${esc(x.title)}: ${T('e.' + x.code)}</div>`).join('')}</div>` : ''
  const notes = r ? r.notes.map(x => `<div class="warn"><div>${T('e.' + x.code)}</div></div>`).join('') : ''
  put('#view', center(job.result === 'done' && !bad ? 'l' : 'r', job.result === 'done' && !bad ? 'check' : 'alert', title, job.error ? T('e.' + job.error) : job.result === 'cancelled' ? T('stoppedText') : f.library ? T('openApp') : '',
    `${facts ? `<div class="facts">${facts}</div>` : ''}${warn}${notes}${job.detail ? `<div class="detail">${esc(job.detail)}</div>` : ''}<div class="row2">${button('compare', T('back'), true)}</div>`))
}

function draw() {
  drawDevices()
  const job = S.job, d = current()
  if (finished) drawReport(finished)
  else if (job && !job.result && job.kind === 'compare') {
    const steps = S.computer.kind ? ['library', 'phone', 'phone_library', 'compare'] : ['phone', 'compare']
    const at = steps.indexOf(job.step)
    if (job.step !== 'library') slowSince = 0
    else if (!slowSince) slowSince = Date.now()
    const asks = S.computer.platform === 'darwin' && slowSince && Date.now() - slowSince > 4000 ? `<p>${T('askMac')}</p>` : ''
    put('#view', center('v', 'refresh', T('comparing', { name: esc(d?.name || '') }), '', `<div class="steps">${steps.map((s, n) => `<div class="${n === at ? 'now' : ''}"><span class="dot">${n < at ? icon('check') : '<i></i>'}</span>${T('step.' + s)}</div>`).join('')}</div>${asks}`))
  } else if (plan) drawPlan()
  else if (job && job.result === 'failed' && job.kind === 'compare' && job.device === device) put('#view', center('r', 'alert', T('error'), T('e.' + job.error), `${job.detail ? `<div class="detail">${esc(job.detail)}</div>` : ''}<div class="row2">${button('compare', T('retry'), true)}</div>`))
  else if (S.adb === 'no_adb' && !d) put('#view', center('v', 'phone', T('noAdb'), T('noAdbText'), `<div class="row2">${button('adb', T('getAdb'), true)}${button('add', T('addFolder'))}</div>`))
  else if (!all().length) put('#view', center('v', 'phone', T('noPhone'), T('noPhoneText'), `<div class="row2">${button('add', T('add'), true)}</div>`))
  else if (!d) put('#view', center('v', 'phone', T('pickPhone'), T('pickPhoneText')))
  else put('#view', center('v', 'phone', esc(d.name), T(d.state === 'device' ? 'pickPhoneText' : d.state === 'unauthorized' ? 'unauthorized' : 'offline'), d.state === 'device' ? `<div class="row2">${button('compare', T('compare'), true)}</div>` : ''))
  drawBar()
}

// ---- Dialogs

let form = {}
function dialog(html, title) {
  const el = $('#dialog')
  const html2 = `<div class="in"><div class="dh"><h2>${title}</h2><button data-do="close" aria-label="${T('close')}">${icon('x')}</button></div>${html}</div>`
  el.innerHTML = html2
  if (!el.open) el.showModal()
}
const problem = () => (form.error ? `<div class="err" role="alert">${esc(form.error)}</div>` : '')

function addDialog() {
  const tab = form.tab || 'wifi'
  const body = {
    wifi: () => `${S.nearby.map(n => `<div class="found">${icon('phone')}<span class="grow cut">${esc(n.address)}</span><button class="pill" data-connect="${esc(n.address)}">${T('connect')}</button></div>`).join('')}
      <form class="line" data-form="connect"><label class="field"><span>${T('address')}</span><input name="address" placeholder="192.168.1.20:5555" value="${esc(form.address)}" autocomplete="off" spellcheck="false" autofocus></label><button class="pill main" ${form.busy ? 'disabled' : ''}>${T('connect')}</button></form>
      <p class="muted">${T('addressHint')}</p>${form.ok ? `<p>${esc(form.ok)}</p>` : ''}${form.part !== 'pair' ? problem() : ''}<hr>
      <details ${form.part === 'pair' ? 'open' : ''}><summary>${T('pairTitle')}</summary><p class="muted" style="margin:8px 0">${T('pairText')}</p>
      <form class="line" data-form="pair"><label class="field"><span>${T('pairAddress')}</span><input name="address" placeholder="192.168.1.20:37123" value="${esc(form.pairAddress)}" autocomplete="off" spellcheck="false"></label><label class="field" style="max-width:110px"><span>${T('code')}</span><input name="code" placeholder="123456" inputmode="numeric" autocomplete="off"></label><button class="pill" ${form.busy ? 'disabled' : ''}>${T('pair')}</button></form>${form.part === 'pair' ? problem() : ''}</details>`,
    usb: () => `<ol><li>${T('usb1')}</li><li>${T('usb2')}</li><li>${T('usb3')}</li></ol><p class="muted">${T('usbAfter')}</p>`,
    folder: () => `<p class="muted">${T('folderText')}</p><form class="line" data-form="folder"><label class="field"><span>${T('folderPath')}</span><input name="path" value="${esc(form.path)}" spellcheck="false"></label><button type="button" class="pill" data-do="pick">${T('choose')}</button><button class="pill main">${T('addIt')}</button></form>${problem()}`,
  }[tab]()
  dialog(`<div class="tabs" role="tablist">${[['wifi', 'addWifi'], ['usb', 'addUsb'], ['folder', 'addFolder']].map(([id, w]) => `<button role="tab" data-tab="${id}" aria-selected="${id === tab}">${T(w)}</button>`).join('')}</div>${body}`, T('addTitle'))
}

function settingsDialog() {
  const s = S.settings
  const choice = (name, list) => `<label class="field"><span>${T(name)}</span><select data-setting="${name}">${list.map(([v, w]) => `<option value="${v}" ${s[name] === v ? 'selected' : ''}>${w}</option>`).join('')}</select></label>`
  const path = p => `<div class="path"><bdi>${esc(p)}</bdi></div>`
  dialog(`<div class="line">${choice('language', [['', T('auto')], ['ru', 'Русский'], ['en', 'English']])}${choice('theme', [['auto', T('auto')], ['light', T('light')], ['dark', T('dark')]])}</div>
    <div class="field"><span>${T('libraryFile')}</span>${path(s.library === 'none' ? T('libNone') : S.computer.file || T('libNotFound'))}<div class="line wrap"><button class="pill" data-do="library">${T('choose')}</button><button class="pill" data-do="libauto">${T('libAuto')}</button><button class="pill" data-do="libnone">${T('libNone')}</button></div></div>
    <div class="field"><span>${T('musicFolder')}</span><div class="line">${path(S.computer.root)}<button class="pill" data-do="root">${T('choose')}</button>${s.music_root ? `<button class="pill" data-do="rootauto">${T('reset')}</button>` : ''}</div></div>
    <div class="field"><span>${T('backups')}</span><div class="line" style="align-items:center"><p class="muted" style="flex:1">${T('backupsText')}</p><button class="pill" data-do="backups">${T('open')}</button></div></div>${problem()}`, T('settings'))
}

async function historyDialog() {
  const list = await api('history')
  dialog(list.length ? `<div class="log">${list.map(h => {
    const f = h.done
    const text = [f.songsToPhone && `${T('songs', { n: f.songsToPhone })} ${T('fPhone')}`, f.songsToComputer && `${T('songs', { n: f.songsToComputer })} ${T('fComputer')}`, f.hearts && `${T('hearts', { n: f.hearts })} ${T('fMusic')}`, f.playlists && `${T('lists', { n: f.playlists })} ${T('fMusic')}`, f.library && `${T('fLibrary').toLowerCase()} ${T('fLibraryText')}`, h.failed.length && `${T('failed').toLowerCase()}: ${h.failed.length}`, !h.complete && T('stopped').toLowerCase()].filter(Boolean).join(', ')
    return `<details><summary>${esc(h.device)}, ${when(h.time)}<small>${esc(text)}</small></summary><div class="names">${h.songs.map(s => `<div class="cut">${s.dir === 'phone' ? '→' : '←'} ${esc([s.artist, s.title].filter(Boolean).join(' — '))}</div>`).join('')}${h.hearts.map(s => `<div class="cut">${s.heart ? '♥' : '♡'} ${esc([s.artist, s.title].filter(Boolean).join(' — '))}</div>`).join('')}${h.failed.map(s => `<div class="err">${esc(s.title)}: ${T('e.' + s.code)}</div>`).join('')}</div></details>`
  }).join('')}</div>` : `<p class="muted">${T('noHistory')}</p>`, T('history'))
}

window.askClose = () => dialog(`<p>${T('closeText')}</p><div class="line"><button class="pill danger" data-do="stopclose">${T('stopClose')}</button><button class="pill" data-do="close">${T('keep')}</button></div>`, T('closeTitle'))

let toastTimer
function toast(text) {
  const el = $('#toast')
  el.textContent = text
  el.hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { el.hidden = true }, 4500)
}

// ---- What the buttons do

async function choose(id) {
  if (S.job && !S.job.result) return toast(T('e.busy'))
  device = id
  finished = null
  plan = null
  query = ''
  more = {}
  draw()
  if (current()?.state === 'device') await compare()
}
async function compare() {
  finished = null
  plan = null
  await api('compare', { device })
  await tick()
}
async function connect(address) {
  Object.assign(form, { busy: true, error: '', ok: '', part: '', address })
  if ($('#dialog').open) addDialog()
  try {
    const id = await api('connect', { address })
    form = {}
    $('#dialog').close()
    wanted = id
  } catch (e) {
    form.busy = false
    form.error = words(e)
    if ($('#dialog').open) addDialog()
    else toast(form.error)
  }
}
let wanted = null // a device to open as soon as it shows up

async function setting(values) {
  form.error = ''
  try { await api('settings', values) } catch (e) { form.error = words(e) }
  const fresh = 'library' in values || 'music_root' in values
  await tick()
  if (fresh && !form.error) { plan = null; finished = null; draw() }
  settingsDialog()
}

const actions = {
  add: () => { form = { tab: S.adb === 'no_adb' ? 'folder' : 'wifi' }; addDialog() },
  close: () => $('#dialog').close(),
  settings: () => { form = {}; settingsDialog() },
  history: historyDialog,
  compare,
  apply: async () => {
    const ids = [...picked]
    if (libraryOn()) ids.push(LIB)
    stopping = false
    await api('apply', { ids })
    await tick()
  },
  cancel: async () => { stopping = true; await api('cancel'); drawBar() },
  stopclose: async () => { stopping = true; await api('cancel'); $('#dialog').close() },
  adb: async b => { b.disabled = true; b.textContent = T('getting'); try { await api('adb') } finally { drawn.delete('#view') } },
  pick: async () => { const p = await api('pick', { what: 'folder' }); if (p) { form.path = p; addDialog() } },
  library: async () => { const p = await api('pick', { what: 'library' }); if (p) setting({ library: p }) },
  libauto: () => setting({ library: '' }),
  libnone: () => setting({ library: 'none' }),
  root: async () => { const p = await api('pick', { what: 'folder' }); if (p) setting({ music_root: p }) },
  rootauto: () => setting({ music_root: '' }),
  backups: () => api('backups'),
}

const guard = f => async e => { try { await f(e) } catch (x) { console.error(x); toast(words(x)) } }

document.addEventListener('click', guard(async e => {
  if (e.target === $('#dialog')) return $('#dialog').close()
  const b = e.target.closest('button')
  if (!b) return
  const d = b.dataset
  if (d.do) return actions[d.do](b)
  if (d.device) return choose(d.device)
  if (d.connect) return connect(d.connect)
  if (d.tab) { form = { tab: d.tab }; return addDialog() }
  if (d.forget) { await api('forget', { path: d.forget }); if (device === 'folder:' + d.forget) { device = null; plan = null } return tick() }
  if (d.disconnect) { await api('disconnect', { address: d.disconnect }); if (device === d.disconnect) { device = null; plan = null } return tick() }
  if (d.open) { e.preventDefault(); open[d.open] = b.getAttribute('aria-expanded') !== 'true'; return draw() }
  if (d.more) { more[d.more] = (more[d.more] || PAGE) + PAGE * 3; return draw() }
  if (d.hide) {
    e.preventDefault()
    const item = plan.items.find(i => i.id === d.hide)
    picked.delete(item.id)
    await api('hide', { id: item.id, on: item.group !== 'hidden' })
    keep = true
    return tick()
  }
}))
let keep = false // the next plan is the same one, slightly changed: keep what is checked

document.addEventListener('change', guard(async e => {
  const t = e.target, d = t.dataset
  if (d.item) t.checked ? picked.add(d.item) : picked.delete(d.item)
  else if (d.group) {
    const g = [...groups('phone'), ...groups('computer')].find(g => g.key === d.group)
    g.items.filter(i => !i.locked && found(i)).forEach(i => (t.checked ? picked.add(i.id) : picked.delete(i.id)))
  } else if ('library' in d) t.checked ? picked.add(LIB) : picked.delete(LIB)
  else if (d.setting) return setting({ [d.setting]: t.value })
  else return
  drawn.delete('#view')
  draw()
}))
document.addEventListener('input', e => {
  if (e.target.id !== 'q') return
  query = e.target.value.trim().toLowerCase().normalize('NFC')
  const raw = e.target.value
  draw()
  const q = $('#q')
  q.value = raw
  q.focus()
  q.setSelectionRange(raw.length, raw.length)
})
document.addEventListener('submit', guard(async e => {
  e.preventDefault()
  const v = Object.fromEntries(new FormData(e.target))
  if (e.target.dataset.form === 'connect') return connect(v.address)
  try {
    if (e.target.dataset.form === 'pair') {
      Object.assign(form, { part: 'pair', error: '', pairAddress: v.address })
      await api('pair', v)
      form = { ok: T('paired'), address: v.address.split(':')[0] + ':' }
      return addDialog()
    }
    const id = await api('folder', v)
    $('#dialog').close()
    await tick()
    return choose(id)
  } catch (x) {
    Object.assign(form, { error: words(x), path: v.path })
    addDialog()
  }
}))
// A cover that is not there leaves the note under it.
document.addEventListener('error', e => { if (e.target.tagName === 'IMG') e.target.remove() }, true)
document.addEventListener('keydown', e => {
  if (!(e.metaKey || e.ctrlKey)) return
  if (e.key === 'f' && $('#q')) { e.preventDefault(); $('#q').focus() }
  if (e.key === 'r') { e.preventDefault(); if (device && !(S.job && !S.job.result)) compare().catch(x => toast(words(x))) }
})

// ---- Following the program

const night = matchMedia('(prefers-color-scheme: dark)')
function dress() {
  setLanguage(S.settings.language)
  const dark = S.settings.theme === 'dark' || (S.settings.theme === 'auto' && night.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}
night.addEventListener('change', () => S && dress())

let running = false
async function tick() {
  if (running) { while (running) await new Promise(r => setTimeout(r, 20)) }
  running = true
  try {
    const was = S && S.job
    S = await api('state', { seen })
    dress()
    if ('plan' in S) {
      seen = S.version
      plan = S.plan && S.device === device ? S.plan : S.plan && !device ? ((device = S.device), S.plan) : null
      if (plan && !keep) {
        picked = new Set(plan.items.filter(i => i.on).map(i => i.id))
        if (plan.library && plan.library.on) picked.add(LIB)
      }
      keep = false
      drawn.delete('#view')
    }
    if (S.job && S.job.kind === 'apply' && S.job.result && was && !was.result && was.kind === 'apply') finished = S.job
    if (S.job && S.job.kind === 'compare') S.job.device = device
    draw()
    if (wanted && S.devices.some(d => d.id === wanted && d.state === 'device')) {
      const id = wanted
      wanted = null
      setTimeout(guard(() => choose(id)), 0)
    } else if (!started && !device) {
      // Opens the phone from last time as soon as it is there.
      const last = S.devices.find(d => d.id === S.settings.last && d.state === 'device')
      if (last) { started = true; setTimeout(guard(() => choose(last.id)), 0) }
    }
  } finally { running = false }
}
async function follow() {
  let wait = 1500
  try {
    await tick()
    if (S.job && !S.job.result) wait = 300
  } catch (e) { console.error(e) }
  setTimeout(follow, wait)
}
follow()
