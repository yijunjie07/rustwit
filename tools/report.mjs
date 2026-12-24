#!/usr/bin/env node
// 用法：node tools/report.mjs [记录.jsonl]      不写文件名就用 .play/records 里最新的一局
import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url'
import { parse, text } from '../app/ui/report.js'

export function load(file) {
  const tale = file.replace(/\.jsonl$/, '-复盘.txt')
  return parse(fs.readFileSync(file, 'utf8'), fs.existsSync(tale) ? fs.readFileSync(tale, 'utf8') : '').report
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  let f = process.argv[2]
  if (!f) { const d = path.join(path.dirname(fileURLToPath(import.meta.url)), '../.play/records'); f = fs.existsSync(d) && fs.readdirSync(d).filter(x => /^\d.*\.jsonl$/.test(x)).map(x => path.join(d, x)).sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs)[0] }
  if (!f) { console.log('还没有对局记录。'); process.exit(0) }
  console.log(text(load(f)))
}
