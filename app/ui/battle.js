// 小地图回放：每 10 秒一帧，中间按直线补上
const STEP = 400 // 一帧放多久（毫秒），10 分钟的局约 24 秒放完
export function battle(canvas, head, fs, moved) {
  const [W, H] = head.map, cols = 48, cell = W / cols, still = matchMedia('(prefers-reduced-motion: reduce)'); let at = 0, playing = 0, prev = 0
  const last = new Map(); fs.forEach((f, i) => { for (const id of f.units.keys()) last.set(id, i) })
  function draw() {
    const css = getComputedStyle(document.documentElement), c = n => css.getPropertyValue('--' + n).trim(), box = canvas.getBoundingClientRect(), d = devicePixelRatio || 1; if (!box.width) return
    const w = Math.round(box.width * d), h = Math.round(w * H / W); if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h }
    const g = canvas.getContext('2d'), k = canvas.width / W, i = Math.floor(at), f = fs[i], next = fs[i + 1], p = at - i, ink = [c('ai'), c('foe'), c('ai')]
    g.fillStyle = c('rock'); g.fillRect(0, 0, canvas.width, canvas.height)
    if (head.ground) for (let n = 0; n < head.ground.length; n++) { const v = head.ground[n]; if (v === '0') continue; g.fillStyle = c(v === '1' ? 'land' : 'water'); g.fillRect(Math.floor(n % cols * cell * k), Math.floor(Math.floor(n / cols) * cell * k), Math.ceil(cell * k) + 1, Math.ceil(cell * k) + 1) }
    for (const fixed of [true, false]) for (const [id, u] of f.units) {
      if (u.fixed !== fixed) continue; const n = next?.units.get(id), x = (u.x + (n ? (n.x - u.x) * p : 0)) * k, y = (u.y + (n ? (n.y - u.y) * p : 0)) * k
      g.globalAlpha = u.hp < 0 ? .4 : u.side === 2 ? .6 : 1; g.fillStyle = ink[u.side]; const r = (fixed ? /Factory|commandCenter/.test(u.kind) ? 5 : 3.2 : 2.6) * d
      if (fixed) g.fillRect(x - r, y - r, 2 * r, 2 * r); else { g.beginPath(); g.arc(x, y, r, 0, 7); g.fill() }
    }
    g.lineWidth = 1.5 * d; for (const back of [1, 2]) for (const [id, u] of fs[i - back]?.units ?? []) if (last.get(id) === i - back && !u.fixed) { // 刚没了的兵
      g.globalAlpha = Math.max(0, 1 - (back - 1 + p) / 2); g.strokeStyle = ink[u.side]; const x = u.x * k, y = u.y * k, r = 3.5 * d; g.beginPath(); g.moveTo(x - r, y - r); g.lineTo(x + r, y + r); g.moveTo(x + r, y - r); g.lineTo(x - r, y + r); g.stroke()
    }
    g.globalAlpha = 1; moved(at, playing > 0)
  }
  function tick(now) {
    if (!playing) return; if (!canvas.isConnected) { playing = 0; return }
    at = Math.min(fs.length - 1, at + Math.max(0, now - prev) / STEP); prev = now; if (at >= fs.length - 1) playing = 0
    if (still.matches && playing) { const real = at; at = Math.floor(at); draw(); at = real } else draw(); if (playing) playing = requestAnimationFrame(tick)
  }
  new ResizeObserver(draw).observe(canvas)
  return {
    seek(i) { at = Math.max(0, Math.min(fs.length - 1, i)); draw() }, time(t) { let i = 0; while (i < fs.length - 1 && fs[i + 1].t <= t) i++; this.seek(i) },
    toggle() { if (playing) { cancelAnimationFrame(playing); playing = 0; draw() } else { if (at >= fs.length - 1) at = 0; prev = performance.now(); playing = requestAnimationFrame(tick) } }
  }
}
