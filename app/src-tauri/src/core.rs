//! 和界面无关的部分：找游戏、安装、还原、对局记录、打包、查更新。
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs, io::{self, BufRead, Read, Seek, SeekFrom, Write}, path::{Path, PathBuf}};
#[cfg(unix)]
use std::process::Command;

pub type Res<T> = Result<T, String>;
fn say<E: std::fmt::Display>(what: &str) -> impl Fn(E) -> String + '_ { move |e| format!("{what}：{e}") }

#[derive(Serialize, Deserialize, Clone, Debug)]
#[serde(default)]
pub struct Prefs { pub brain: String, pub keep: String, pub limit_mb: u64, pub game: Option<PathBuf>, pub stars: Vec<String> }
impl Default for Prefs { fn default() -> Self { Prefs { brain: String::new(), keep: "ai".into(), limit_mb: 500, game: None, stars: vec![] } } }
impl Prefs {
    pub fn load(base: &Path) -> Self { fs::read_to_string(base.join("设置.json")).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default() }
    pub fn save(&self, base: &Path) -> Res<()> {
        fs::create_dir_all(base).map_err(say("建不了数据文件夹"))?; let tmp = base.join("设置.json.tmp");
        fs::write(&tmp, serde_json::to_string_pretty(self).unwrap()).and_then(|_| fs::rename(&tmp, base.join("设置.json"))).map_err(say("设置没存上"))
    }
}

// ---------- 大脑 ----------
/// 每个大脑一个文件夹：brain.json、brain.jar（我们自己的代码）、ai.patch（改游戏哪几个字节）、可选的权重文件。
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Brain { #[serde(default)] pub id: String, pub name: String, #[serde(default)] pub order: i32, #[serde(default)] pub props: BTreeMap<String, String>, #[serde(default)] pub files: Vec<String>, pub class: String, pub class_sha256: String, pub patched_sha256: String, #[serde(skip)] pub dir: PathBuf }
pub fn brains(dirs: &[PathBuf]) -> Vec<Brain> {
    let mut v: Vec<Brain> = vec![];
    for d in dirs.iter().filter_map(|d| fs::read_dir(d).ok()).flatten().flatten().map(|e| e.path()) {
        let Some(mut b) = fs::read_to_string(d.join("brain.json")).ok().and_then(|s| serde_json::from_str::<Brain>(&s).ok()) else { continue };
        b.id = d.file_name().unwrap_or_default().to_string_lossy().into(); b.dir = d; if v.iter().all(|x| x.id != b.id) { v.push(b) }
    }
    v.sort_by_key(|b| b.order); v
}

// ---------- 找游戏 ----------
pub fn is_game(p: &Path) -> bool { p.join("game-lib.jar").is_file() }
fn steam_roots() -> Vec<PathBuf> {
    let home = PathBuf::from(std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).unwrap_or_default());
    if cfg!(target_os = "macos") { vec![home.join("Library/Application Support/Steam")] }
    else if cfg!(windows) { windows_roots() }
    else { vec![home.join(".steam/steam"), home.join(".local/share/Steam")] }
}
/// Windows 上 Steam 常常不在 C 盘：先问注册表，再看每个盘的常见位置。
#[cfg(windows)]
fn windows_roots() -> Vec<PathBuf> {
    use winreg::{enums::*, RegKey};
    let ask = |root, key: &str, name: &str| RegKey::predef(root).open_subkey(key).and_then(|k| k.get_value::<String, _>(name)).ok().map(|s| PathBuf::from(s.replace('/', "\\")));
    let mut v: Vec<PathBuf> = [ask(HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"), ask(HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"), ask(HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")].into_iter().flatten().collect();
    v.extend(["ProgramFiles(x86)", "ProgramFiles"].iter().filter_map(std::env::var_os).map(|p| PathBuf::from(p).join("Steam")));
    for c in 'C'..='Z' { for d in ["Steam", "SteamLibrary", r"Program Files (x86)\Steam", r"Program Files\Steam", r"Games\Steam", r"Games\SteamLibrary"] { v.push(PathBuf::from(format!("{c}:\\{d}"))) } }
    v
}
#[cfg(not(windows))]
fn windows_roots() -> Vec<PathBuf> { vec![] }
/// 选文件夹时选到上一层或里面一层也认得。
pub fn near(d: &Path) -> Option<PathBuf> {
    let mut v = vec![d.to_path_buf(), d.join("Rusted Warfare"), d.join("common/Rusted Warfare"), d.join("steamapps/common/Rusted Warfare")]; v.extend(d.ancestors().skip(1).take(3).map(Path::to_path_buf)); v.into_iter().find(|p| is_game(p))
}
/// Steam 可以有好几个游戏库，路径写在 libraryfolders.vdf 里。
pub fn libraries(vdf: &str) -> Vec<PathBuf> {
    vdf.lines().filter_map(|l| { let mut p = l.trim().split('"').filter(|s| !s.trim().is_empty()); (p.next()? == "path").then(|| p.next().map(|s| PathBuf::from(s.replace("\\\\", "\\")))).flatten() }).collect()
}
pub fn find_game(prefs: &Prefs) -> Option<PathBuf> {
    let mut v: Vec<PathBuf> = prefs.game.iter().cloned().collect();
    for r in steam_roots() {
        let mut libs = vec![r.clone()]; libs.extend(libraries(&fs::read_to_string(r.join("steamapps/libraryfolders.vdf")).unwrap_or_default()));
        v.extend(libs.into_iter().map(|l| l.join("steamapps/common/Rusted Warfare")));
    }
    v.into_iter().find(|p| is_game(p))
}

// ---------- 安装和还原 ----------
fn hash(b: &[u8]) -> String { Sha256::digest(b).iter().map(|b| format!("{b:02x}")).collect() }
fn hash_file(p: &Path) -> Res<String> { Ok(hash(&fs::read(p).map_err(say("读不了文件"))?)) }
/// 补丁：C 偏移 长度 = 从游戏自己的文件里抄；A 长度 内容 = 加上我们的几个字节。
fn patch(old: &[u8], p: &[u8]) -> Option<Vec<u8>> {
    let (mut out, mut i) = (vec![], 0); let num = |i: usize| p.get(i..i + 4).map(|b| u32::from_le_bytes(b.try_into().unwrap()) as usize);
    while i < p.len() { match p[i] {
        b'C' => { let (a, n) = (num(i + 1)?, num(i + 5)?); out.extend_from_slice(old.get(a..a.checked_add(n)?)?); i += 9 }
        b'A' => { let n = num(i + 1)?; out.extend_from_slice(p.get(i + 5..i + 5 + n)?); i += 5 + n }
        _ => return None } }
    Some(out)
}
const MARK: &str = "rwbrain/agent/Hook.class";
fn ours(jar: &Path) -> Res<bool> { let z = zip::ZipArchive::new(fs::File::open(jar).map_err(say("读不了游戏文件"))?).map_err(say("游戏文件坏了"))?; let r = z.index_for_name(MARK).is_some(); Ok(r) }
#[derive(Serialize, Deserialize, Clone, Debug, Default)]
pub struct Installed { pub brain: String, pub stamp: String, pub original_sha256: String, pub send_reports: Option<String> }
fn folder(game: &Path) -> PathBuf { game.join("rw-brain") }
fn stamp(b: &Brain) -> String { let mut s = String::new(); for f in ["brain.json", "brain.jar", "ai.patch"].into_iter().chain(b.files.iter().map(String::as_str)) { s += &hash_file(&b.dir.join(f)).unwrap_or_default() } hash(s.as_bytes()) }
/// 装着哪个大脑；Steam 更新或校验过文件后，游戏自己就变回原版了，这里返回 None。
pub fn installed(game: &Path) -> Option<Installed> { if !ours(&game.join("game-lib.jar")).ok()? { return None } Some(fs::read_to_string(folder(game).join("installed.json")).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default()) }
pub fn outdated(i: &Installed, b: &Brain) -> bool { i.brain != b.id || i.stamp != stamp(b) }
#[cfg(unix)]
fn game_open(_: &Path) -> bool { Command::new("pgrep").args(["-f", "[c]om.corrodinggames.rts.java.Main"]).output().is_ok_and(|o| o.status.success()) }
/// Windows 上游戏开着时会占住 game-lib.jar：要求独占打开它，报“正被使用”（32、33）就是开着。
#[cfg(windows)]
fn game_open(game: &Path) -> bool {
    use std::os::windows::fs::OpenOptionsExt;
    fs::OpenOptions::new().read(true).write(true).share_mode(0).open(game.join("game-lib.jar")).is_err_and(|e| matches!(e.raw_os_error(), Some(32 | 33)))
}
/// 先写到旁边再换名：中途断电也不会留下半个文件。
fn swap(to: &Path, data: &[u8]) -> Res<()> {
    let tmp = to.with_extension("new"); fs::write(&tmp, data).map_err(say("写不了游戏文件夹"))?; if let Ok(m) = fs::metadata(to) { let _ = fs::set_permissions(&tmp, m.permissions()); }
    fs::rename(&tmp, to).map_err(|e| { let _ = fs::remove_file(&tmp); format!("换不了游戏文件，请先关掉铁锈战争：{e}") })
}
fn ini(game: &Path, key: &str, v: Option<&str>) -> Option<String> {
    let p = game.join("preferences.ini"); let s = fs::read_to_string(&p).ok()?; let mut old = None;
    let mut l: Vec<String> = s.lines().map(|l| match l.split_once(':') { Some((k, x)) if k == key => { old = Some(x.to_string()); v.map_or(l.into(), |v| format!("{key}:{v}")) } _ => l.into() }).collect();
    if let (None, Some(v)) = (&old, v) { l.push(format!("{key}:{v}")) } if v.is_some() { let _ = fs::write(&p, l.join("\n") + "\n"); } old
}
pub fn settings(game: &Path, base: &Path, b: &Brain, keep: &str) -> Res<()> {
    let esc = |s: &str| s.replace('\\', "\\\\"); let d = folder(game); let mut s = format!("rwbrain.version={}\n", b.id);
    for (k, v) in &b.props { s += &format!("{k}={}\n", esc(&v.replace("{dir}", &d.to_string_lossy()))) }
    if keep != "none" { s += &format!("rwbrain.log={}\n", esc(&base.join("records").to_string_lossy())) } if keep == "all" { s += "rwbrain.log.net=true\n" }
    fs::write(d.join("settings.properties"), s).map_err(say("写不了设置"))
}
/// 游戏自己写在 Main 里的版本号，只用来在报错时告诉人。
fn game_version<R: Read + Seek>(z: &mut zip::ZipArchive<R>) -> String {
    let mut b = vec![]; if let Ok(mut f) = z.by_name("com/corrodinggames/rts/java/Main.class") { let _ = f.read_to_end(&mut b); } let key = b"Game Version: ";
    b.windows(key.len()).position(|w| w == key).map(|i| b[i + key.len()..].iter().take(16).take_while(|c| c.is_ascii_alphanumeric() || **c == b'.').map(|c| *c as char).collect()).filter(|s: &String| !s.is_empty()).unwrap_or("看不出".into())
}
pub fn install(game: &Path, base: &Path, b: &Brain, keep: &str) -> Res<()> {
    if game_open(game) { return Err("请先关掉铁锈战争".into()) }
    let jar = game.join("game-lib.jar"); let d = folder(game); let backup = d.join("game-lib.original"); let mut info = installed(game).unwrap_or_default();
    let source = if ours(&jar)? { if !backup.is_file() || hash_file(&backup)? != info.original_sha256 { return Err("原版备份不见了。请在 Steam 里“验证游戏文件的完整性”，再安装".into()) } backup.clone() } else { jar.clone() };
    let raw = fs::read(&source).map_err(say("读不了游戏文件"))?;
    // 先在内存里全部做好、核对过，再动游戏
    let bad = say("游戏文件坏了"); let mut z = zip::ZipArchive::new(io::Cursor::new(&raw)).map_err(&bad)?; let mut old = vec![];
    let seen = game_version(&mut z); if let Ok(mut f) = z.by_name(&b.class) { f.read_to_end(&mut old).map_err(say("读不了游戏文件"))?; }
    if hash(&old) != b.class_sha256 { return Err(format!("这份游戏文件和 Steam 正式版 1.15 不一样，没有改动它（版本 {seen}，编号 {}）", &hash(&raw)[..8])) }
    let new = patch(&old, &fs::read(b.dir.join("ai.patch")).map_err(say("大脑文件不完整"))?).filter(|n| hash(n) == b.patched_sha256).ok_or("大脑文件坏了，请重新下载")?;
    let mut w = zip::ZipWriter::new(io::Cursor::new(vec![])); let o = zip::write::SimpleFileOptions::default(); let fail = say("安装失败");
    for i in 0..z.len() { let f = z.by_index_raw(i).map_err(&fail)?; if f.name() == b.class { drop(f); w.start_file(&b.class, o).map_err(&fail)?; w.write_all(&new).map_err(say("安装失败"))?; } else { w.raw_copy_file(f).map_err(&fail)?; } }
    let mut mine = zip::ZipArchive::new(fs::File::open(b.dir.join("brain.jar")).map_err(say("大脑文件不完整"))?).map_err(&fail)?;
    for i in 0..mine.len() { let f = mine.by_index_raw(i).map_err(&fail)?; if f.name().starts_with("rwbrain/") && f.is_file() { w.raw_copy_file(f).map_err(&fail)? } }
    let out = w.finish().map_err(&fail)?.into_inner();

    fs::create_dir_all(&d).map_err(say("写不了游戏文件夹"))?; let sum = hash(&raw);
    if source == jar { swap(&backup, &raw)?; if hash_file(&backup)? != sum { return Err("备份没写好，游戏没有改动".into()) } }
    for f in &b.files { fs::copy(b.dir.join(f), d.join(f)).map_err(say("大脑文件不完整"))?; }
    settings(game, base, b, keep)?;
    if info.original_sha256.is_empty() { info.send_reports = ini(game, "sendReports", Some("false")) } // 改过大脑的游戏崩溃时，不该把报告发给原作者
    info.brain = b.id.clone(); info.stamp = stamp(b); info.original_sha256 = sum;
    fs::write(d.join("installed.json"), serde_json::to_string_pretty(&info).unwrap()).map_err(say("写不了设置"))?;
    swap(&jar, &out)
}
pub fn restore(game: &Path) -> Res<()> {
    let Some(info) = installed(game) else { return Ok(()) }; if game_open(game) { return Err("请先关掉铁锈战争".into()) }
    let d = folder(game); let raw = fs::read(d.join("game-lib.original")).ok().filter(|r| hash(r) == info.original_sha256).ok_or("原版备份不见了。请在 Steam 里“验证游戏文件的完整性”，就会变回原版")?;
    swap(&game.join("game-lib.jar"), &raw)?; if hash_file(&game.join("game-lib.jar"))? != info.original_sha256 { return Err("还原后核对不上，请在 Steam 里“验证游戏文件的完整性”".into()) }
    if let Some(v) = &info.send_reports { ini(game, "sendReports", Some(v)); }
    fs::remove_dir_all(d).map_err(say("游戏已还原，但清不掉 rw-brain 文件夹"))
}

// ---------- 对局记录 ----------
#[derive(Serialize, Clone, Debug)]
pub struct Match { pub id: String, pub date: String, pub map: String, pub level: Option<i64>, pub seconds: i64, pub result: String, pub sides: Vec<String>, pub star: bool, pub bytes: u64 }
fn ends(p: &Path) -> io::Result<(serde_json::Value, serde_json::Value)> {
    let mut f = fs::File::open(p)?; let mut head = String::new(); io::BufReader::new(&f).read_line(&mut head)?;
    let n = f.metadata()?.len(); f.seek(SeekFrom::Start(n.saturating_sub(1 << 19)))?; let mut b = vec![]; f.read_to_end(&mut b)?;
    let last = String::from_utf8_lossy(&b).lines().rev().find_map(|l| serde_json::from_str(l).ok()).unwrap_or_default();
    Ok((serde_json::from_str(&head).unwrap_or_default(), last))
}
fn seconds_of_day(s: &str) -> i64 { s.get(11..19).map(|t| t.split('-').fold(0, |a, x| a * 60 + x.parse::<i64>().unwrap_or(0))).unwrap_or(-99) }
/// 一局里每个 AI 各写一份；同一张图、开头相差不到 10 秒的算同一局。
pub fn matches(base: &Path, stars: &[String]) -> Vec<Match> {
    let mut files: Vec<PathBuf> = fs::read_dir(base.join("records")).into_iter().flatten().flatten().map(|e| e.path()).filter(|p| p.extension().is_some_and(|x| x == "jsonl")).collect();
    files.sort(); let mut v: Vec<Match> = vec![];
    for p in files {
        let id = p.file_stem().unwrap().to_string_lossy().to_string(); if id.len() < 19 || !id.is_char_boundary(19) { continue }
        let Ok((h, l)) = ends(&p) else { continue }; if h["format"] != 1 { continue }
        let map = h["name"].as_str().unwrap_or("").trim_start_matches(|c| c == '[').split_once(']').map(|x| x.1).unwrap_or(h["name"].as_str().unwrap_or("")).trim().to_string();
        let won = l["end"].as_str(); let (against, with) = (h["against"] == true, h["with"] == true);
        // 从玩家的角度说：AI 是对手时，AI 输就是你赢
        let result = match won { None => "", Some(w) => if against { if w == "win" { "你输了" } else { "你赢了" } } else if with { if w == "win" { "你赢了" } else { "你输了" } } else if w == "win" { "AI 赢" } else { "AI 输" } };
        let secs = l["at"].as_i64().or(l["t"].as_i64()).unwrap_or(0);
        let size = p.metadata().map(|m| m.len()).unwrap_or(0) + tale(&p).metadata().map(|m| m.len()).unwrap_or(0);
        if let Some(m) = v.last_mut() { if m.map == map && m.date.get(..10) == id.get(..10) && (seconds_of_day(&id) - seconds_of_day(&m.id)).abs() < 10 { m.sides.push(id); m.seconds = m.seconds.max(secs); m.bytes += size; if m.result.is_empty() || result.starts_with('你') { m.result = result.into() } continue } }
        v.push(Match { date: format!("{} {}", &id[..10], id[11..16].replace('-', ":")), star: stars.contains(&id), sides: vec![id.clone()], id, map, level: h["level"].as_i64(), seconds: secs, result: result.into(), bytes: size });
    }
    v.reverse(); v
}
fn tale(p: &Path) -> PathBuf { p.with_file_name(format!("{}-复盘.txt", p.file_stem().unwrap().to_string_lossy())) }
fn record(base: &Path, id: &str) -> Res<PathBuf> { // 只认记录文件夹里的名字
    if id.contains(['/', '\\']) || id.contains("..") { return Err("记录名不对".into()) }
    let p = base.join("records").join(format!("{id}.jsonl")); if p.is_file() { Ok(p) } else { Err("找不到这局记录".into()) }
}
pub fn read(base: &Path, id: &str) -> Res<(String, String)> { let p = record(base, id)?; Ok((fs::read_to_string(&p).map_err(say("读不了记录"))?, fs::read_to_string(tale(&p)).unwrap_or_default())) }
/// 超过上限就删最旧的；收藏的不删。
pub fn trim(base: &Path, prefs: &Prefs) {
    let all = matches(base, &prefs.stars); let mut total: u64 = all.iter().map(|m| m.bytes).sum();
    for m in all.iter().rev() {
        if total <= prefs.limit_mb * 1_000_000 { break } if m.star { continue }
        for s in &m.sides { if let Ok(p) = record(base, s) { let _ = fs::remove_file(tale(&p)); let _ = fs::remove_file(p); } } total -= m.bytes;
    }
}
pub fn pack(base: &Path, ids: &[String], to: &Path) -> Res<()> {
    let mut z = zip::ZipWriter::new(fs::File::create(to).map_err(say("建不了压缩包"))?); let o = zip::write::SimpleFileOptions::default();
    for id in ids { let p = record(base, id)?; for f in [p.clone(), tale(&p)] { if !f.is_file() { continue }
        z.start_file(f.file_name().unwrap().to_string_lossy(), o).map_err(say("打包失败"))?; z.write_all(&fs::read(&f).map_err(say("读不了记录"))?).map_err(say("打包失败"))?; } }
    z.finish().map_err(say("打包失败"))?; Ok(())
}

// ---------- 更新 ----------
#[derive(Serialize, Deserialize, Debug, PartialEq)]
pub struct Release { #[serde(rename(deserialize = "tag_name"))] pub version: String, #[serde(rename(deserialize = "html_url"))] pub url: String }
pub fn newer(a: &str, b: &str) -> bool { let f = |s: &str| s.trim_start_matches('v').split('.').map(|x| x.parse::<u32>().unwrap_or(0)).collect::<Vec<_>>(); f(a) > f(b) }
/// 连不上、还没发布过、没有新版：都返回 None，照常使用。
pub fn update(api: &str, now: &str) -> Option<Release> {
    let r: Release = ureq::get(api).set("User-Agent", "rw-brain").set("Accept", "application/vnd.github+json").timeout(std::time::Duration::from_secs(8)).call().ok()?.into_json().ok()?;
    (newer(&r.version, now) && r.url.starts_with("https://github.com/")).then_some(r)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn tmp(n: &str) -> PathBuf { let d = std::env::temp_dir().join(format!("rwapp-{n}-{}", std::process::id())); let _ = fs::remove_dir_all(&d); fs::create_dir_all(d.join("records")).unwrap(); d }
    fn game(d: &Path, id: &str, head: &str, last: &str) { fs::write(d.join(format!("records/{id}.jsonl")), format!("{{\"format\":1,{head}}}\n{{\"t\":10}}\n{last}")).unwrap(); fs::write(d.join(format!("records/{id}-复盘.txt")), "0:10  开局\n").unwrap(); }
    #[test] fn groups_sides_and_tells_the_result_from_the_players_view() {
        let d = tmp("list");
        game(&d, "2026-12-23_20-51-02-team1", r#""name":"[p2]Lake (2p)","level":2,"against":true"#, "{\"end\":\"loss\",\"at\":700}\n");
        game(&d, "2026-12-23_20-51-03-team2", r#""name":"[p2]Lake (2p)","level":2,"against":true"#, "{\"t\":690}\n{\"t\":70"); // 写到一半就退出
        game(&d, "2026-12-23_21-30-00-team1", r#""name":"[p2]Lake (2p)","level":0,"against":true"#, "{\"end\":\"win\",\"at\":60}\n");
        game(&d, "2026-12-24_21-30-00-team1", r#""name":"Ice","level":0"#, "{\"t\":500}\n");
        let m = matches(&d, &["2026-12-23_21-30-00-team1".into()]);
        assert_eq!(m.iter().map(|x| (x.map.as_str(), x.result.as_str(), x.seconds, x.sides.len(), x.star)).collect::<Vec<_>>(), [("Ice", "", 500, 1, false), ("Lake (2p)", "你输了", 60, 1, true), ("Lake (2p)", "你赢了", 700, 2, false)]);
        assert_eq!(m[2].date, "2026-12-23 20:51"); assert_eq!(read(&d, &m[2].id).unwrap().1, "0:10  开局\n");
        assert!(read(&d, "../设置").is_err()); fs::remove_dir_all(d).unwrap();
    }
    #[test] fn trims_oldest_but_never_starred() {
        let d = tmp("trim"); for h in 10..14 { game(&d, &format!("2026-12-23_{h}-00-00-team1"), r#""name":"A""#, &format!("{{\"t\":1,\"x\":\"{}\"}}\n", "x".repeat(400_000))); }
        trim(&d, &Prefs { limit_mb: 1, stars: vec!["2026-12-23_10-00-00-team1".into()], ..Prefs::default() });
        assert_eq!(matches(&d, &[]).iter().map(|m| m.id[11..13].to_string()).collect::<Vec<_>>(), ["13", "10"]); fs::remove_dir_all(d).unwrap();
    }
    #[test] fn reads_unfinished_big_matches() { // 大图后期一条记录有几十 KB
        let d = tmp("big"); game(&d, "2026-12-23_10-00-00-team1", r#""name":"A""#, &format!("{{\"t\":10}}\n{{\"t\":620,\"units\":\"{}\"}}\n", "x".repeat(60_000)));
        assert_eq!(matches(&d, &[])[0].seconds, 620); fs::remove_dir_all(d).unwrap();
    }
    #[test] fn packs_only_records() {
        let d = tmp("pack"); game(&d, "2026-12-23_10-00-00-team1", r#""name":"A""#, ""); let z = d.join("a.zip"); pack(&d, &["2026-12-23_10-00-00-team1".into()], &z).unwrap();
        let a = zip::ZipArchive::new(fs::File::open(&z).unwrap()).unwrap(); let mut n: Vec<_> = a.file_names().map(String::from).collect(); n.sort();
        assert_eq!(n, ["2026-12-23_10-00-00-team1-复盘.txt", "2026-12-23_10-00-00-team1.jsonl"]); assert!(pack(&d, &["../x".into()], &z).is_err()); fs::remove_dir_all(d).unwrap();
    }
    #[test] fn finds_the_game_near_a_picked_folder() {
        let t = std::env::temp_dir().join(format!("rw-near-{}", std::process::id())); let g = t.join("steamapps/common/Rusted Warfare"); fs::create_dir_all(g.join("mods/units")).unwrap(); fs::write(g.join("game-lib.jar"), b"").unwrap();
        for d in [t.clone(), t.join("steamapps"), t.join("steamapps/common"), g.clone(), g.join("mods"), g.join("mods/units")] { assert_eq!(near(&d), Some(g.clone()), "{d:?}") }
        assert_eq!(near(&std::env::temp_dir()), None); fs::remove_dir_all(t).unwrap();
    }
    #[test] fn reads_steam_libraries() { assert_eq!(libraries("\"0\"\n{\n\t\"path\"\t\t\"D:\\\\Steam Games\"\n\t\"label\"\t\t\"\"\n}"), [PathBuf::from("D:\\Steam Games")]); }
    fn zip_of(p: &Path, files: &[(&str, &[u8])]) { let mut z = zip::ZipWriter::new(fs::File::create(p).unwrap()); for (n, b) in files { z.start_file(*n, zip::write::SimpleFileOptions::default()).unwrap(); z.write_all(b).unwrap() } z.finish().unwrap(); }
    fn entry(p: &Path, n: &str) -> Option<Vec<u8>> { let mut z = zip::ZipArchive::new(fs::File::open(p).unwrap()).unwrap(); let mut v = vec![]; let mut f = z.by_name(n).ok()?; f.read_to_end(&mut v).unwrap(); drop(f); Some(v) }
    #[test] fn installs_switches_and_restores_byte_for_byte() {
        let d = tmp("inst"); let g = d.join("game"); let bd = d.join("brain-9"); fs::create_dir_all(&g).unwrap(); fs::create_dir_all(&bd).unwrap(); let jar = g.join("game-lib.jar");
        zip_of(&jar, &[("a.class", b"hello world"), ("b.class", b"other")]); fs::write(g.join("preferences.ini"), "x:1\nsendReports:true\n").unwrap(); let before = fs::read(&jar).unwrap();
        zip_of(&bd.join("brain.jar"), &[(MARK, b"hook"), ("org/asm.class", b"no")]); fs::write(bd.join("net.buy"), "w").unwrap(); fs::write(bd.join("brain.json"), "{}").unwrap();
        fs::write(bd.join("ai.patch"), [&b"C\0\0\0\0\x06\0\0\0"[..], b"A\x03\0\0\0our", b"C\x05\0\0\0\x06\0\0\0"].concat()).unwrap();
        let mut b = Brain { id: "brain-9".into(), name: "x".into(), order: 0, props: [("rwbrain.buy".to_string(), "{dir}/net.buy".to_string())].into(), files: vec!["net.buy".into()], class: "a.class".into(), class_sha256: "0".into(), patched_sha256: hash(b"hello our world"), dir: bd.clone() };
        assert!(install(&g, &d, &b, "ai").unwrap_err().contains("1.15")); assert_eq!(fs::read(&jar).unwrap(), before); assert!(!g.join("rw-brain").exists()); // 版本不对：什么都没动
        b.class_sha256 = hash(b"hello world"); install(&g, &d, &b, "ai").unwrap(); let i = installed(&g).unwrap(); assert!(!outdated(&i, &b));
        assert_eq!((entry(&jar, "a.class").unwrap(), entry(&jar, "b.class").unwrap(), entry(&jar, MARK).unwrap(), entry(&jar, "org/asm.class")), (b"hello our world".to_vec(), b"other".to_vec(), b"hook".to_vec(), None));
        let s = fs::read_to_string(g.join("rw-brain/settings.properties")).unwrap(); assert!(s.contains("rwbrain.buy=") && s.contains("net.buy") && s.contains("records") && !s.contains("log.net")); assert!(fs::read_to_string(g.join("preferences.ini")).unwrap().contains("sendReports:false"));
        fs::write(bd.join("net.buy"), "w2").unwrap(); assert!(outdated(&i, &b)); install(&g, &d, &b, "none").unwrap(); assert!(!outdated(&installed(&g).unwrap(), &b)); // 换大脑：备份仍是真正的原版
        restore(&g).unwrap(); assert_eq!(fs::read(&jar).unwrap(), before); assert!(!g.join("rw-brain").exists() && installed(&g).is_none()); assert_eq!(fs::read_to_string(g.join("preferences.ini")).unwrap(), "x:1\nsendReports:true\n");
        install(&g, &d, &b, "ai").unwrap(); fs::write(g.join("rw-brain/game-lib.original"), "坏").unwrap(); assert!(restore(&g).unwrap_err().contains("Steam")); assert!(install(&g, &d, &b, "ai").is_err()); // 备份坏了：不乱动，告诉人怎么办
        zip_of(&jar, &[("a.class", b"hello world")]); assert!(installed(&g).is_none()); install(&g, &d, &b, "ai").unwrap(); restore(&g).unwrap(); fs::remove_dir_all(d).unwrap(); // Steam 自己换回原版后可以再装
    }
    /// 拿真游戏的副本装一遍：RW_TEST_GAME=副本文件夹；留给外面的脚本接着跑
    #[test] #[ignore = "要装了游戏才能跑"] fn real_game_copy() {
        let g = PathBuf::from(std::env::var_os("RW_TEST_GAME").expect("RW_TEST_GAME")); let b = brains(&[Path::new(env!("CARGO_MANIFEST_DIR")).join("../brains")]);
        if std::env::var_os("RW_TEST_RESTORE").is_some() { restore(&g).unwrap() } else { for b in &b { install(&g, &g, b, "none").unwrap(); assert!(!outdated(&installed(&g).unwrap(), b)) } }
    }
    #[test] fn compares_versions() { assert!(newer("v0.10.0", "0.9.9")); assert!(!newer("v0.1.0", "0.1.0")); assert_eq!(update("http://127.0.0.1:9/none", "0.1.0"), None); }
}
