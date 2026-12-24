#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod core;
use crate::core::{self as rw, Prefs, Res};
use std::{path::PathBuf, process::Command, sync::Mutex};
use tauri::{AppHandle, Manager, State};
use tauri_plugin_dialog::DialogExt;

// 还没有公开仓库：填上 https://api.github.com/repos/<用户>/<仓库>/releases/latest 就会查更新
const RELEASES: Option<&str> = option_env!("RW_RELEASES");

/// 自动测试用：不显示窗口，界面连上后台就退出
fn smoke() -> bool { std::env::var_os("RW_APP_SMOKE").is_some() }

struct App { base: PathBuf, brains: Vec<PathBuf>, prefs: Mutex<Prefs>, busy: Mutex<()> }

#[tauri::command(async)]
fn state(a: State<App>) -> serde_json::Value {
    let mut p = a.prefs.lock().unwrap(); let b = rw::brains(&a.brains); let game = rw::find_game(&p); let on = game.as_deref().and_then(rw::installed);
    if let Some(i) = on.as_ref().filter(|i| b.iter().any(|x| x.id == i.brain)) { p.brain = i.brain.clone() } else if b.iter().all(|x| x.id != p.brain) { p.brain = b.first().map(|x| x.id.clone()).unwrap_or_default() }
    let old = on.as_ref().is_some_and(|i| b.iter().find(|x| x.id == p.brain).is_some_and(|x| rw::outdated(i, x)));
    serde_json::json!({ "game": game, "installed": on.is_some(), "outdated": old, "brains": b, "prefs": *p, "version": env!("CARGO_PKG_VERSION") })
}
/// 设置里的“保留对战”和“空间上限”；已经装好的话马上生效（下次开游戏时）
#[tauri::command(async)]
fn save(a: State<App>, keep: String, limit_mb: u64) -> Res<()> {
    let mut p = a.prefs.lock().unwrap(); p.keep = keep; p.limit_mb = limit_mb.max(1); p.save(&a.base)?; rw::trim(&a.base, &p);
    if let Some(g) = rw::find_game(&p) { if let Some(i) = rw::installed(&g) { if let Some(b) = rw::brains(&a.brains).iter().find(|b| b.id == i.brain) { rw::settings(&g, &a.base, b, &p.keep)? } } } Ok(())
}
#[tauri::command(async)]
fn pick_game(app: AppHandle) -> Res<bool> {
    let Some(d) = app.dialog().file().blocking_pick_folder() else { return Ok(false) }; let d = d.into_path().map_err(|e| e.to_string())?;
    let d = rw::near(&d).ok_or("这个文件夹里没有铁锈战争")?;
    let a = app.state::<App>(); let mut p = a.prefs.lock().unwrap(); p.game = Some(d); p.save(&a.base)?; Ok(true)
}
#[tauri::command(async)]
fn install(a: State<App>, brain: String) -> Res<()> {
    let _one = a.busy.lock().unwrap(); let mut p = a.prefs.lock().unwrap(); let g = rw::find_game(&p).ok_or("没找到铁锈战争")?;
    let all = rw::brains(&a.brains); let b = all.iter().find(|b| b.id == brain).ok_or("没有这个大脑")?; rw::install(&g, &a.base, b, &p.keep)?; p.brain = brain; p.save(&a.base)
}
#[tauri::command(async)]
fn restore(a: State<App>) -> Res<()> { let _one = a.busy.lock().unwrap(); let g = rw::find_game(&a.prefs.lock().unwrap()).ok_or("没找到铁锈战争")?; rw::restore(&g) }
#[tauri::command(async)]
fn matches(app: AppHandle) -> Vec<rw::Match> {
    let a = app.state::<App>(); let p = a.prefs.lock().unwrap().clone(); rw::trim(&a.base, &p); let m = rw::matches(&a.base, &p.stars);
    if smoke() { println!("自检：界面已连上，大脑 {} 个，记录 {} 局", rw::brains(&a.brains).len(), m.len()); app.exit(0) } m
}
#[tauri::command(async)]
fn read(a: State<App>, id: String) -> Res<(String, String)> { rw::read(&a.base, &id) }
#[tauri::command]
fn star(a: State<App>, id: String, on: bool) -> Res<()> { let mut p = a.prefs.lock().unwrap(); p.stars.retain(|x| *x != id); if on { p.stars.push(id) } p.save(&a.base) }
/// explorer 自己解析命令行：路径有空格时必须原样加引号，不能让 Rust 再转义一次。
#[cfg(windows)] fn reveal(to: &std::path::Path) -> std::io::Result<std::process::Child> { use std::os::windows::process::CommandExt; Command::new("explorer").raw_arg(format!("/select,\"{}\"", to.display())).spawn() }
#[cfg(not(windows))] fn reveal(_: &std::path::Path) -> std::io::Result<std::process::Child> { unreachable!() }
#[tauri::command(async)]
fn pack(app: AppHandle, ids: Vec<String>, name: String) -> Res<()> {
    let dir = app.path().download_dir().map_err(|e| e.to_string())?; let safe: String = name.chars().filter(|c| c.is_alphanumeric() || " -_.()".contains(*c)).collect();
    let mut to = dir.join(format!("{safe}.zip")); let mut n = 2; while to.exists() { to = dir.join(format!("{safe} {n}.zip")); n += 1 }
    rw::pack(&app.state::<App>().base, &ids, &to)?;
    let _ = if cfg!(target_os = "macos") { Command::new("open").arg("-R").arg(&to).spawn() } else if cfg!(windows) { reveal(&to) } else { Command::new("xdg-open").arg(&dir).spawn() }; Ok(())
}
#[tauri::command(async)]
fn update() -> Option<rw::Release> { rw::update(RELEASES?, env!("CARGO_PKG_VERSION")) }
#[tauri::command]
fn open_update(url: String) { // 只开 GitHub 的发布页
    if !url.starts_with("https://github.com/") { return }
    let _ = if cfg!(target_os = "macos") { Command::new("open").arg(url).spawn() } else if cfg!(windows) { Command::new("explorer").arg(url).spawn() } else { Command::new("xdg-open").arg(url).spawn() };
}

fn main() {
    tauri::Builder::default().plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let base = std::env::var_os("RW_APP_DATA").map(PathBuf::from).unwrap_or(app.path().app_data_dir()?);
            let brains = vec![base.join("brains"), app.path().resource_dir()?.join("brains")]; let prefs = Prefs::load(&base);
            app.manage(App { base, brains, prefs: Mutex::new(prefs), busy: Mutex::new(()) });
            if !smoke() { if let Some(w) = app.get_webview_window("main") { w.show()? } } Ok(())
        })
        .invoke_handler(tauri::generate_handler![state, save, pick_game, install, restore, matches, read, star, pack, update, open_update])
        .run(tauri::generate_context!()).expect("界面打不开");
}
