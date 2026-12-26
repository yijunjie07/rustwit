// 赛后复盘：读大脑自己的记录（只含它当时能看到的），找转折点，挑这局最值得学的几条。App 和 tools/report.mjs 共用。
const NAME = { extractorT1: '一级矿', extractorT2: '二级矿', extractorT3: '三级矿', landFactory: '陆军厂', airFactory: '空军厂', seaFactory: '船厂', mechFactory: '机甲厂', heavyTank: '重型坦克', c_tank: '坦克', hoverTank: '悬浮坦克', heavyHoverTank: '重型悬浮坦克', c_artillery: '火炮', c_helicopter: '直升机', gunShip: '武装直升机', lightGunship: '轻型直升机', c_interceptor: '拦截机', missileShip: '导弹舰', battleShip: '战列舰', gunBoat: '炮艇', c_mammothTank: '猛犸坦克', c_laserTank: '激光坦克', builder: '工程兵', scout: '侦察兵', c_turret_t1: '炮塔', c_antiAirTurret: '防空塔', attackSubmarine: '潜艇', lightSub: '小潜艇', commandCenter: '指挥中心', fabricatorT1: '造钱厂', fabricatorT2: '二级造钱厂', dropship: '运输机', hovercraft: '登陆艇', amphibiousJet: '水陆两栖机', bomber: '轰炸机', heavyInterceptor: '重型拦截机', heavyArtillery: '重型火炮', heavyAAShip: '重型防空舰', plasmaTank: '等离子坦克', c_antiAirTurretT2: '二级防空塔', c_turret_t2_gun: '二级炮塔', c_turret_t2_flame: '喷火塔', c_turret_t1_artillery: '火炮塔', mechGun: '机枪机甲', mechMissile: '导弹机甲', mechArtillery: '火炮机甲', antiNukeLauncherC: '反核塔', aaBeamGunship: '防空光束机', builderShip: '工程船', missileTank: '导弹坦克', combatEngineer: '战斗工程兵', missileAirship: '导弹飞艇', spyDrone: '侦察机', repairbay: '维修站', laserDefence: '激光防御', outpostT1: '前哨', experimentalLandFactory: '实验工厂', artillery: '火炮' }
const INCOME = { extractorT1: 12, extractorT2: 18, extractorT3: 30, extractorT3_overclocked: 45, extractorT3_reinforced: 30 } // 每秒，1.15 实测
const clock = s => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`
const sum = (o, f) => Object.entries(o).reduce((a, [k, v]) => a + (k.endsWith('*') ? 0 : f(k) * v), 0)
const mines = r => sum(r.own, k => k in INCOME ? 1 : 0), income = r => 27 + sum(r.own, k => INCOME[k] || 0)
const factories = r => sum(r.own, k => /^(land|air|sea|mech)Factory/.test(k) ? 1 : 0)

export function report(rows, story = []) {
  rows = rows.filter(r => r.own); if (rows.length < 6) return null
  const end = rows.at(-1), at = t => rows.reduce((a, r) => Math.abs(r.t - t) < Math.abs(a.t - t) ? r : a)
  // 转折点：3 分钟后，一分钟里“陆军 + 五分钟的收入”偏离这局平常涨速最多的几处，互相至少隔 90 秒。开局人人都在涨，不算
  const worth = r => r.power + income(r) * 300, jumps = []
  for (const r of rows) { if (r.t < 240) continue; const p = at(r.t - 60); jumps.push({ t: p.t, to: r.t, d: worth(r) - worth(p), rel: (worth(r) - worth(p)) / Math.max(12000, worth(p)), a: p, b: r }) }
  const usual = jumps.map(j => j.rel).sort((a, b) => a - b)[jumps.length >> 1] || 0, turns = []; for (const j of jumps) j.rel -= usual
  for (const j of jumps.sort((x, y) => Math.abs(y.rel) - Math.abs(x.rel))) if (Math.abs(j.rel) > .17 && Math.sign(j.rel) === Math.sign(j.d) && turns.length < 3 && turns.every(k => Math.abs(k.t - j.t) > 90)) turns.push(j)
  turns.sort((x, y) => x.t - y.t)
  const points = turns.map(j => {
    const dm = mines(j.b) - mines(j.a), dp = j.b.power - j.a.power, di = income(j.b) - income(j.a), what = []
    if (Math.abs(dp) > 500) what.push(`陆军 ${j.a.power} → ${j.b.power}`)
    if (dm) what.push(`矿 ${mines(j.a)} → ${mines(j.b)} 口`)
    if (di) what.push(`每秒收入 ${income(j.a)} → ${income(j.b)}`)
    const why = story.filter(s => s.t >= j.t - 30 && s.t <= j.to && !/^矿扩张|^半分钟/.test(s.text)).slice(-2).map(s => `${clock(s.t)} ${s.text}`)
    return { t: j.t, good: j.rel > 0, what: what.join('，'), why }
  })
  // 能学什么：每条都要有这局的数字作证，按说服力排，只留三条
  const L = [], add = (w, title, proof) => L.push({ w, title, proof }), m5 = at(300), n = rows.length
  const rich = rows.filter(r => r.t > 60 && r.money > 2500).length / n, hidden = rows.filter(r => r.t > 180 && r.seenPower > r.power * 1.3).length / n
  const peak = rows.reduce((a, r) => mines(r) > mines(a) ? r : a), lost = mines(peak) - mines(end), waves = story.filter(s => /波出击/.test(s.text)), back = story.filter(s => /^撤退/.test(s.text)), changes = story.filter(s => /^战略：/.test(s.text))
  if (end.t > 300 && mines(m5) >= 5) add(mines(m5) >= 9 ? 3.4 : 2.5, '先占矿再升级', `5 分钟时有 ${mines(m5)} 口矿，每秒进账约 ${income(m5)}。新矿约 1 分钟回本，升二级要约 4 分钟`)
  if (end.t > 300 && mines(m5) <= 3) add(6, '矿太少，后面处处吃亏', `5 分钟时只有 ${mines(m5)} 口矿，每秒进账约 ${income(m5)}`)
  if (mines(peak) >= 4 && lost >= mines(peak) / 2) add(5 + lost / 2, '矿要有人看', `${clock(peak.t)} 有 ${mines(peak)} 口矿，结束时只剩 ${mines(end)} 口`)
  if (rich > .2) add(4 + rich * 6, '钱要花掉', `${Math.round(rich * 100)}% 的时间存款超过 2500，这时该加工厂`)
  if (end.t > 300 && rich < .05) add(2.8, '钱几乎不闲着', `存款${rich < .005 ? '从没' : '很少'}超过 2500，结束时有 ${factories(end)} 座工厂`)
  if (back.length >= 2) add(4, '打不过就走', `撤退了 ${back.length} 次，例如 ${clock(back[0].t)} ${back[0].text.replace(/^撤退：/, '')}`)
  if (waves.length) { const g = /我方 (\d+).*地面兵力 (\d+)/.exec(waves[0].text); if (g && +g[2] > 0) add(+g[1] > +g[2] * 1.3 ? 3.2 : 2, '攒够了再出击', `第 1 波在 ${clock(waves[0].t)}，我方 ${g[1]}，它估计对方地面兵力 ${g[2]}`) }
  const fall = points.find(p => !p.good && p.why.length); if (fall) add(6, '最伤的一次', `${clock(fall.t)} 起一分钟内${fall.what}。当时：${fall.why.at(-1)}`)
  const wing = Math.max(...rows.map(r => sum(r.own, k => /gunShip|helicopter|Gunship/.test(k) ? 1 : 0))), sea = Math.max(...rows.map(r => r.own.battleShip || 0))
  if (wing >= 12) add(4.2, '飞机要成群出动', `最多时有 ${wing} 架，攒成一队才出发，不一架一架送`)
  if (sea >= 2) add(4.3, '打水面用战列舰', `造了战列舰，最多时 ${sea} 艘。1500 块 1200 血，导弹舰 900 块只有 350 血，但打潜艇还得靠导弹舰`)
  const trick = story.find(s => /埋伏圈|^换家|敌后工厂建成|被骗走/.test(s.text)); if (trick) add(5.5, '出其不意', `${clock(trick.t)} ${trick.text}`)
  if (hidden > .3) add(4, '侦察到的兵力长期比自己多', `${Math.round(hidden * 100)}% 的时间已知敌军比我方多三成以上`)
  if (changes.length > 2) add(3.5, '局势变了就换打法', `一共换了 ${changes.length - 1} 次，最后是“${changes.at(-1).text.replace(/^战略：/, '').replace(/（.*/, '')}”`)
  return { minutes: end.t / 60, points, lessons: L.sort((a, b) => b.w - a.w).slice(0, 3), army: Object.entries(end.own).filter(([k]) => NAME[k] && !/extractor|Factory|builder/.test(k) && !k.endsWith('*')).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k, v]) => `${NAME[k]} ${v}`) }
}
const FIXED = /extractor|Factory|urret|commandCenter|fabricator|antiNuke|nukeLaunch|repairbay|laserDefence|outpost|base/i
/** 每 10 秒一帧：谁的什么在哪儿。方：0 AI，1 它的对手，2 它的盟友 */
export function frames(rows) {
  const kind = [], side = {}
  return rows.filter(r => r.units).map(r => {
    for (const [k, v] of Object.entries(r.kinds)) kind[v] = k
    for (const k of Object.keys(r.purse)) { const [, w, t] = /^([a-z]+)(\d+)$/.exec(k); side[t] = { me: 0, foe: 1, friend: 2 }[w] }
    const m = new Map(); for (const u of r.units.split(';')) { const [id, t, k, x, y, hp] = u.split(',').map(Number); if (side[t] != null) m.set(id, { side: side[t], kind: kind[k], x, y, hp, fixed: FIXED.test(kind[k]) }) }
    return { t: r.t, units: m, purse: r.purse }
  })
}
/** 双方对比：[说法, AI, 对手]。对手有几家时合起来算 */
export function versus(fs) {
  if (fs.length < 6) return []
  const count = (f, side, re) => [...f.units.values()].filter(u => u.side === side && u.hp >= 0 && re.test(u.kind)).length, most = (side, re) => Math.max(...fs.map(f => count(f, side, re)))
  const money = who => { const v = fs.filter(f => f.t > 60).map(f => Object.entries(f.purse).filter(([k]) => k.startsWith(who)).reduce((a, [, x]) => a + x, 0)); return Math.round(v.reduce((a, x) => a + x, 0) / v.length) }
  const last = new Map(); for (const f of fs) for (const [id, u] of f.units) if (!u.fixed && !/builder|scout|hovercraft|dropship/i.test(u.kind)) last.set(id, [u.side, f.t]) // 最后一次露面
  const end = fs.at(-1).t, made = s => [...last.values()].filter(q => q[0] === s).length, lost = s => [...last.values()].filter(q => q[0] === s && q[1] < end).length, five = fs.find(f => f.t >= 300), mine = /^extractor/, fac = /Factory/
  return [five && ['5 分钟时的矿', count(five, 0, mine), count(five, 1, mine)], ['最多时的矿', most(0, mine), most(1, mine)], ['最多时的工厂', most(0, fac), most(1, fac)], ['平均存款', money('me'), money('foe')], ['造过的兵', made(0), made(1)], ['损失的兵', lost(0), lost(1)]].filter(Boolean)
}
export function text(r) {
  if (!r) return '这局太短，没什么可复盘的。'
  const o = [`这局 ${clock(r.minutes * 60)}（以下是 AI 的视角，只含它当时看得到的）`, '', '转折点']
  if (!r.points.length) o.push('  没有明显的大起大落')
  for (const p of r.points) { o.push(`  ${clock(p.t)}  ${p.good ? '变好' : '变坏'}：${p.what || '小幅变化'}`); for (const w of p.why) o.push(`         ${w}`) }
  o.push('', '你能学什么'); r.lessons.forEach((l, i) => o.push(`  ${i + 1}. ${l.title}`, `     ${l.proof}`))
  if (r.army.length) o.push('', `结束时的主要兵力：${r.army.join('，')}`)
  return o.join('\n')
}
/** 游戏里的代号换成中文；名字后面的 + 是把它升级 */
const plain = t => t.replace(/(目标 )?([A-Za-z_]\w*)(\+?)/g, (x, aim, n, up) => NAME[n] ? (aim ? '目标' : '') + (up ? '升级' : '') + NAME[n] : x).replace(/升(?=[一二三]级矿)/g, '升成')
export function parse(jsonl, tale) {
  const rows = jsonl.split('\n').filter(Boolean).flatMap(l => { try { return [JSON.parse(l)] } catch { return [] } }) // 游戏中途退出时最后一行可能不完整
  const story = tale.split('\n').flatMap(l => { const m = /^(\d+):(\d\d)\s+(.*)$/.exec(l); return m ? [{ t: m[1] * 60 + +m[2], text: plain(m[3]) }] : [] })
  return { rows, story, frames: frames(rows), report: report(rows, story) }
}
