import { parse, versus } from './report.js'
import { battle } from './battle.js'
const { invoke } = window.__TAURI__.core, $ = id => document.getElementById(id)
const clock = s => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`, LEVEL = { '-2': '很简单', '-1': '简单', 0: '中等', 1: '困难', 2: '很难', 3: '不可能' }
let S, games = [], picked = [], error = ''

// 建元素；文字一律当文字放，记录里的内容不会变成网页代码
function el(tag, attrs = {}, ...kids) {
  const e = /^(svg|polyline|circle|line|text)$/.test(tag) ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) k.startsWith('on') ? e.addEventListener(k.slice(2), v) : v !== false && v != null && e.setAttribute(k, v)
  e.append(...kids.filter(k => k != null && k !== false)); return e
}
const show = (...x) => { $('main').replaceChildren(...x.filter(Boolean)); $('main').scrollTop = 0 }
const fail = e => { error = String(e); $('main').querySelector('.err')?.remove(); $('main').prepend(el('p', { class: 'err', role: 'alert' }, error)) }
const act = f => async (...a) => { try { await f(...a) } catch (e) { fail(e) } }

async function refresh() {
  S = await invoke('state'); error = ''
  $('brain').replaceChildren(...S.brains.map(b => el('option', { value: b.id }, b.name))); $('brain').value = S.prefs.brain; $('which').hidden = S.brains.length < 2; buttons()
  games = await invoke('matches'); picked = picked.filter(id => games.some(g => g.id === id)); list()
}
function buttons() {
  const other = S.installed && $('brain').value !== S.prefs.brain
  $('install').hidden = S.installed && !S.outdated && !other; $('install').textContent = !S.game ? '选择游戏文件夹' : other ? '换成这个大脑' : S.installed ? '更新大脑' : '安装'; $('restore').hidden = !S.installed
}
const working = f => act(async () => { const b = [$('install'), $('restore'), $('brain')]; b.forEach(x => x.disabled = true); $('main').querySelector('.err')?.remove(); try { await f() } finally { await refresh(); b.forEach(x => x.disabled = false) } })
function list() {
  $('list').replaceChildren(...games.map(g => el('div', { class: 'game', role: 'option', tabindex: 0, 'data-id': g.id, 'aria-selected': picked.includes(g.id), onclick: e => pick(g.id, e.metaKey || e.ctrlKey), onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(g.id, e.metaKey || e.ctrlKey) } } },
    el('b', {}, (g.star ? '★ ' : '') + (g.map || '未知地图')), el('span', {}, g.result || '未打完'), el('small', {}, g.date.slice(5)), el('small', {}, clock(g.seconds)))))
}
const pick = act(async (id, more) => { picked = more ? picked.includes(id) ? picked.filter(x => x !== id) : [...picked, id] : [id]; list(); $('list').querySelector(`[data-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true }); picked.length > 1 ? several() : picked.length ? await one(games.find(g => g.id === picked[0])) : show() })
const pack = gs => act(async () => invoke('pack', { ids: gs.flatMap(g => g.sides), name: gs.length > 1 ? `铁锈对战 ${gs.length} 局` : `铁锈对战 ${gs[0].map} ${gs[0].date.replace(':', '-')}` }))
function several() { const gs = games.filter(g => picked.includes(g.id)); show(el('header', {}, el('h1', {}, `${gs.length} 局`), el('span'), el('button', { onclick: pack(gs) }, '打包'))) }

async function one(g, side = g.sides[0]) {
  const [jsonl, tale] = await invoke('read', { id: side }), { rows, story, frames: fs, report: r } = parse(jsonl, tale); if (picked[0] !== g.id) return
  const foe = rows[0]?.against ? '你' : '对方', field = r && fs.length > 5 && rows[0].map ? replay(rows[0], fs, foe) : null
  show(
    el('header', {}, el('h1', {}, g.map || '未知地图'), el('span', { class: 'dim' }, [g.result || '未打完', clock(g.seconds), LEVEL[g.level]].filter(Boolean).join('　')),
      el('button', { 'aria-pressed': g.star, onclick: act(async () => { await invoke('star', { id: g.id, on: !g.star }); await refresh(); await one(games.find(x => x.id === g.id), side) }) }, g.star ? '取消收藏' : '收藏'), el('button', { onclick: pack([g]) }, '打包')),
    g.sides.length > 1 && el('div', { class: 'sides' }, ...g.sides.map((s, i) => el('button', { 'aria-pressed': s === side, onclick: act(() => one(g, s)) }, `AI ${i + 1}`))),
    ...(r ? [chart(rows.filter(x => x.own), r.points, foe), field?.view,
      r.points.length && el('section', {}, el('h2', {}, '转折点'), ...r.points.map(p => el('div', { class: 'turn' }, field ? el('button', { class: 'jump', onclick: () => field.time(p.t) }, clock(p.t)) : el('time', {}, clock(p.t)), el('div', {}, el('span', { class: p.good ? '' : 'down' }, (p.good ? '变好　' : '变坏　') + p.what), ...p.why.map(w => el('div', { class: 'dim' }, w)))))),
      el('h2', {}, '你能学什么'), el('ol', { class: 'learn' }, ...r.lessons.map(l => el('li', {}, el('b', {}, l.title), l.proof)))] : [el('p', { class: 'dim' }, '这局太短')]),
    story.length > 0 && el('details', {}, el('summary', {}, '全部经过'), el('div', { class: 'story' }, ...story.flatMap(s => [el('time', {}, clock(s.t)), el('span', {}, s.text)]))))
}
/** 小地图、播放条和双方对比 */
function replay(head, fs, foe) {
  const end = fs.length - 1, play = el('button', { onclick: () => b.toggle() }, '播放'), bar = el('input', { type: 'range', min: 0, max: end, step: 'any', value: 0, 'aria-label': '时间', oninput: () => b.seek(+bar.value) }), now = el('time', {}, '0:00')
  const canvas = el('canvas', { role: 'img', 'aria-label': '小地图', style: `aspect-ratio:${head.map[0]}/${head.map[1]}` })
  const b = battle(canvas, head, fs, (at, on) => { bar.value = at; play.textContent = on ? '暂停' : '播放'; now.textContent = clock(fs[Math.floor(at)].t); const c = document.querySelector('#now'); if (c) { const x = fs[Math.floor(at)].t / fs[end].t * 600; c.setAttribute('x1', x); c.setAttribute('x2', x) } })
  return { time: t => b.time(t), view: el('div', { class: 'field' }, el('div', { style: `width:min(100%,${Math.round(300 * head.map[0] / head.map[1])}px)` }, canvas, el('div', { class: 'bar' }, play, bar, now)),
    el('table', {}, el('tr', {}, el('td'), el('th', { scope: 'col', class: 'ai' }, 'AI'), el('th', { scope: 'col', class: 'foe' }, foe)), ...versus(fs).map(([k, x, y]) => el('tr', {}, el('th', { scope: 'row' }, k), el('td', {}, x), el('td', {}, y))))) }
}
/** 双方兵力；旧记录里没有对方的真实兵力，就画 AI 看到的 */
function chart(rows, points, foe) {
  const real = rows.every(r => r.force); if (real) rows = rows.map(r => ({ ...r, power: r.force[0], seenPower: r.force[1] }))
  const W = 600, H = 120, T = rows.at(-1).t || 1, M = Math.max(1, ...rows.map(r => Math.max(r.power, r.seenPower))), x = t => t / T * W, y = v => H - v / M * H
  const line = (k, c) => el('polyline', { points: rows.map(r => `${x(r.t).toFixed(1)},${y(r[k]).toFixed(1)}`).join(' '), stroke: `var(--${c})` }), at = t => rows.reduce((a, r) => Math.abs(r.t - t) < Math.abs(a.t - t) ? r : a)
  const end = rows.at(-1); let a = y(end.power), b = y(end.seenPower); if (Math.abs(a - b) < 15) { const m = Math.min(H - 8, Math.max(8, (a + b) / 2)), s = a <= b ? -1 : 1; a = m + 8 * s; b = m - 8 * s }
  return el('svg', { viewBox: `0 0 ${W + 90} ${H + 22}`, role: 'img', 'aria-label': `兵力变化：结束时 AI ${end.power}，${real ? foe : '它看到的对方'} ${end.seenPower}` }, el('line', { id: 'now', x1: 0, x2: 0, y1: 0, y2: H, hidden: !real }), line('seenPower', 'foe'), line('power', 'ai'),
    ...points.map(p => el('circle', { cx: x(p.t), cy: y(at(p.t).power), r: 4, fill: 'var(--ai)' })), el('text', { x: W + 8, y: a + 4, style: 'fill:var(--ai)' }, 'AI 兵力'), el('text', { x: W + 8, y: b + 4, style: 'fill:var(--foe)' }, real ? foe + '的兵力' : '看到的对方'),
    el('text', { x: 0, y: H + 18 }, '0:00'), el('text', { x: W, y: H + 18, 'text-anchor': 'end' }, clock(T)))
}

const save = act(() => invoke('save', { keep: S.prefs.keep, limitMb: S.prefs.limit_mb }))
$('brain').onchange = buttons
$('install').onclick = working(async () => { if (!S.game) { if (!await invoke('pick_game')) return; await refresh(); if (S.installed) return } await invoke('install', { brain: $('brain').value }) })
$('restore').onclick = working(() => invoke('restore'))
$('settings').onclick = () => {
  picked = []; list(); const keep = el('select', { onchange: e => { S.prefs.keep = e.target.value; save() } }, el('option', { value: 'ai' }, '只和 AI 的'), el('option', { value: 'all' }, '全部'), el('option', { value: 'none' }, '不保留')); keep.value = S.prefs.keep
  show(el('div', { class: 'set' }, el('label', {}, '保留对战', keep), el('label', {}, '空间上限（MB）', el('input', { type: 'number', min: 50, step: 50, value: S.prefs.limit_mb, onchange: e => { S.prefs.limit_mb = Math.max(50, Math.round(+e.target.value) || 500); e.target.value = S.prefs.limit_mb; save() } })), el('p', { class: 'dim' }, S.version)))
}
// 打完一局切回来，自动显示最新的一局
let last; window.addEventListener('focus', act(async () => { await refresh(); if (games[0] && games[0].id !== last) { last = games[0].id; await pick(last) } }))
act(async () => { await refresh(); if (games[0]) await pick(last = games[0].id); const u = await invoke('update'); if (u) { $('update').textContent = `更新到 ${u.version.replace(/^v/, '')}`; $('update').hidden = false; $('update').onclick = () => invoke('open_update', { url: u.url }) } })()
