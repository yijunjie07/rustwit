import { parse, versus } from './report.js'
import { battle } from './battle.js'
const { invoke } = window.__TAURI__.core, $ = id => document.getElementById(id)
const clock = s => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`, LEVEL = { '-2': '很简单', '-1': '简单', 0: '中等', 1: '困难', 2: '很难', 3: '不可能' }
let S, games = [], picked = [], error = '', choice = '', fresh = null

// 建元素；文字一律当文字放，记录里的内容不会变成网页代码
function el(tag, attrs = {}, ...kids) {
  const e = /^(svg|polyline|circle|line|text)$/.test(tag) ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) k.startsWith('on') ? e.addEventListener(k.slice(2), v) : v !== false && v != null && e.setAttribute(k, v)
  e.append(...kids.filter(k => k != null && k !== false)); return e
}
const top = () => { $('main').scrollTop = 0 }, show = (...x) => { $('main').replaceChildren(...x.filter(Boolean)); top(); requestAnimationFrame(top) }
const fail = e => { error = String(e); $('main').querySelector('.err')?.remove(); $('main').prepend(el('p', { class: 'err', role: 'alert' }, error)) }
const act = f => async (...a) => { try { await f(...a) } catch (e) { fail(e) } }

async function refresh() {
  S = await invoke('state'); error = ''; if (!S.brains.some(b => b.id === choice)) choice = S.prefs.brain
  games = await invoke('matches'); picked = picked.filter(id => games.some(g => g.id === id)); list()
}
const name = m => (m || '未知地图').replace(/_/g, ' ').replace(/\s*\[.*$/, '').replace(/\s*\(\d+p\)/i, '').trim()
const today = new Date().toLocaleDateString('sv')
function list() {
  document.body.classList.toggle('bare', !games.length); $('home').setAttribute('aria-current', !picked.length); $('home').classList.toggle('new', !!fresh); let day = ''
  $('list').replaceChildren(...games.flatMap(g => { const d = g.date.slice(0, 10), head = d !== day && el('h3', {}, d === today ? '今天' : d.slice(5)); day = d
    return [head, el('div', { class: 'game', role: 'option', tabindex: 0, 'data-id': g.id, 'aria-selected': picked.includes(g.id), onclick: e => pick(g.id, e.metaKey || e.ctrlKey), onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(g.id, e.metaKey || e.ctrlKey) } } },
      el('span', {}, name(g.map)), el('small', { class: g.result === '你赢了' ? 'won' : '' }, (g.star ? '★ ' : '') + (g.result.replace(/^你|了$/g, '') || '—')))].filter(Boolean) }))
}
/** 首页：用哪个大脑、战绩、设置 */
function home() {
  picked = []; list(); const now = S.installed && !S.outdated ? S.prefs.brain : '', other = S.installed && choice !== S.prefs.brain
  const does = !S.game ? '选择游戏文件夹' : other ? '换成这个大脑' : S.installed ? S.outdated && '更新大脑' : '安装'
  const go = (what, f, attrs = {}) => { const b = el('button', { ...attrs, onclick: () => work(b, f) }, what); return b }
  const keep = el('select', { 'aria-label': '保留对战', onchange: e => { S.prefs.keep = e.target.value; save() } }, el('option', { value: 'ai' }, '只和 AI 的'), el('option', { value: 'all' }, '全部'), el('option', { value: 'none' }, '不保留')); keep.value = S.prefs.keep
  const count = r => games.filter(g => g.result === r).length
  show(el('div', { class: 'home' }, el('h1', {}, '锈谋'),
    el('div', { role: 'radiogroup', 'aria-label': '大脑' }, ...S.brains.map(b => el('button', { class: 'brain', role: 'radio', 'aria-checked': b.id === choice, onclick: () => { choice = b.id; home() } }, b.name, b.id === now && el('small', {}, '正在用')))),
    does && go(does, install, { class: 'main' }),
    games.length > 0 && el('div', { class: 'score' }, ...[[games.length, '局'], [count('你赢了'), '你赢'], [count('你输了'), '你输']].map(([n, t]) => el('div', {}, el('b', {}, n), t))),
    el('div', { class: 'set' }, el('label', {}, '保留对战', keep),
      el('label', {}, '最多占用', el('span', {}, el('input', { type: 'number', min: 50, step: 50, value: S.prefs.limit_mb, 'aria-label': '最多占用多少 MB', onchange: e => { S.prefs.limit_mb = Math.max(50, Math.round(+e.target.value) || 500); e.target.value = S.prefs.limit_mb; save() } }), ' MB')),
      el('label', {}, '版本 ' + S.version, fresh && el('button', { class: 'go', onclick: () => invoke('open_update', { url: fresh.url }) }, '更新到 ' + fresh.version.replace(/^v/, ''))),
      S.installed && el('label', {}, '游戏原来的 AI', go('还原', () => invoke('restore'))))))
}
const install = async () => { if (!S.game) { if (!await invoke('pick_game')) return; await refresh(); if (S.installed) return } await invoke('install', { brain: choice }) }
/** 按钮上转圈，做完再刷新 */
const work = async (b, f) => { $('main').querySelectorAll('button').forEach(x => x.disabled = true); b.classList.add('busy'); let bad; try { await f() } catch (e) { bad = e } await refresh(); home(); if (bad) fail(bad) }
const pick = act(async (id, more) => { picked = more ? picked.includes(id) ? picked.filter(x => x !== id) : [...picked, id] : [id]; list(); $('list').querySelector(`[data-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true }); picked.length > 1 ? several() : picked.length ? await one(games.find(g => g.id === picked[0])) : home() })
const pack = gs => act(async () => invoke('pack', { ids: gs.flatMap(g => g.sides), name: gs.length > 1 ? `铁锈对战 ${gs.length} 局` : `铁锈对战 ${gs[0].map} ${gs[0].date.replace(':', '-')}` }))
function several() { const gs = games.filter(g => picked.includes(g.id)); show(el('header', {}, el('h1', {}, `${gs.length} 局`), el('span'), el('button', { onclick: pack(gs) }, '打包'))) }

async function one(g, side = g.sides[0]) {
  const [jsonl, tale] = await invoke('read', { id: side }), { rows, story, frames: fs, report: r } = parse(jsonl, tale); if (picked[0] !== g.id) return
  const foe = rows[0]?.against ? '你' : '对方', field = r && fs.length > 5 && rows[0].map ? replay(rows[0], fs, foe) : null
  const tools = [el('button', { 'aria-pressed': g.star, onclick: act(async () => { await invoke('star', { id: g.id, on: !g.star }); await refresh(); await one(games.find(x => x.id === g.id), side) }) }, g.star ? '★ 已收藏' : '☆ 收藏'), el('button', { onclick: pack([g]) }, '打包')]
  show(
    el('header', {}, el('h1', {}, name(g.map)), el('span', { class: 'dim' }, [g.result || '没打完', clock(g.seconds), LEVEL[g.level]].filter(Boolean).join('　')), ...tools),
    g.sides.length > 1 && el('div', { class: 'sides' }, ...g.sides.map((s, i) => el('button', { 'aria-pressed': s === side, onclick: act(() => one(g, s)) }, `AI ${i + 1}`))),
    ...(r ? [field?.view, chart(rows.filter(x => x.own), r.points, foe),
      r.points.length > 0 && el('section', {}, ...r.points.map(p => el('div', { class: 'turn' }, field ? el('button', { class: 'jump', onclick: () => field.time(p.t) }, clock(p.t)) : el('time', {}, clock(p.t)), el('div', {}, el('span', { class: p.good ? '' : 'down' }, (p.good ? '变好　' : '变坏　') + p.what), ...p.why.map(w => el('div', { class: 'dim' }, w.replace(/^\d+:\d\d /, '')))))))] : [el('p', { class: 'dim' }, '这局太短')]),
    (r || story.length > 0) && el('details', {}, el('summary', {}, '更多'), r && el('ol', { class: 'learn' }, ...r.lessons.map(l => el('li', {}, el('b', {}, l.title), l.proof))),
      el('div', { class: 'story' }, ...story.flatMap(s => [el('time', {}, clock(s.t)), el('span', {}, s.text)]))))
}
/** 小地图、播放条和双方对比 */
function replay(head, fs, foe) {
  const end = fs.length - 1, play = el('button', { onclick: () => b.toggle() }, '播放'), bar = el('input', { type: 'range', min: 0, max: end, step: 'any', value: 0, 'aria-label': '时间', oninput: () => b.seek(+bar.value) }), now = el('time', {}, '0:00')
  const canvas = el('canvas', { role: 'img', 'aria-label': '小地图', style: `aspect-ratio:${head.map[0]}/${head.map[1]}` })
  const b = battle(canvas, head, fs, (at, on) => { bar.value = at; play.textContent = on ? '暂停' : '播放'; now.textContent = clock(fs[Math.floor(at)].t); const c = document.querySelector('#now'); if (c) { const x = fs[Math.floor(at)].t / fs[end].t * 600; c.setAttribute('x1', x); c.setAttribute('x2', x) } })
  return { time: t => b.time(t), view: el('div', { class: 'field' }, el('div', { style: `width:min(100%,${Math.round(360 * head.map[0] / head.map[1])}px)` }, canvas, el('div', { class: 'bar' }, play, bar, now)),
    el('table', {}, el('tr', {}, el('td'), el('th', { scope: 'col', class: 'ai' }, 'AI'), el('th', { scope: 'col', class: 'foe' }, foe)), ...versus(fs).map(([k, x, y]) => el('tr', {}, el('th', { scope: 'row' }, k), el('td', {}, x), el('td', {}, y))))) }
}
/** 双方兵力；旧记录里没有对方的真实兵力，就画 AI 看到的 */
function chart(rows, points, foe) {
  const real = rows.every(r => r.force); if (real) rows = rows.map(r => ({ ...r, power: r.force[0], seenPower: r.force[1] }))
  const W = 600, H = 120, T = rows.at(-1).t || 1, M = Math.max(1, ...rows.map(r => Math.max(r.power, r.seenPower))), x = t => t / T * W, y = v => H - v / M * H
  const line = (k, c) => el('polyline', { points: rows.map(r => `${x(r.t).toFixed(1)},${y(r[k]).toFixed(1)}`).join(' '), stroke: `var(--${c})` }), at = t => rows.reduce((a, r) => Math.abs(r.t - t) < Math.abs(a.t - t) ? r : a)
  const end = rows.at(-1); let a = y(end.power), b = y(end.seenPower); if (Math.abs(a - b) < 15) { const m = Math.min(H - 8, Math.max(8, (a + b) / 2)), s = a <= b ? -1 : 1; a = m + 8 * s; b = m - 8 * s }
  return el('svg', { viewBox: `0 0 ${W + 90} ${H + 22}`, preserveAspectRatio: 'xMinYMid meet', role: 'img', 'aria-label': `兵力变化：结束时 AI ${end.power}，${real ? foe : '它看到的对方'} ${end.seenPower}` }, el('line', { id: 'now', x1: 0, x2: 0, y1: 0, y2: H, hidden: !real }), line('seenPower', 'foe'), line('power', 'ai'),
    ...points.map(p => el('circle', { cx: x(p.t), cy: y(at(p.t).power), r: 4, fill: 'var(--ai)' })), el('text', { x: W + 8, y: a + 4, style: 'fill:var(--ai)' }, 'AI 兵力'), el('text', { x: W + 8, y: b + 4, style: 'fill:var(--foe)' }, real ? foe + '的兵力' : '看到的对方'),
    el('text', { x: 0, y: H + 18 }, '0:00'), el('text', { x: W, y: H + 18, 'text-anchor': 'end' }, clock(T)))
}

const save = act(() => invoke('save', { keep: S.prefs.keep, limitMb: S.prefs.limit_mb }))
$('home').onclick = home
// 打完一局切回来，自动显示最新的一局
let last; const latest = async () => { if (games[0] && games[0].id !== last) { last = games[0].id; await pick(last) } else if (!picked.length) home() }
window.addEventListener('focus', act(async () => { await refresh(); await latest() }))
act(async () => { await refresh(); await latest(); fresh = await invoke('update'); if (fresh) { list(); if (!picked.length) home() } })()
