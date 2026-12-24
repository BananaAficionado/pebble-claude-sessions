//! The Python bridge as a child of this program, asked for things through its input and output.

use serde_json::{json, Value};
use std::collections::HashMap;
use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{channel, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const BIGGEST_LOG: u64 = 1_000_000;

#[derive(Default)]
struct Inside {
    /// It stops by itself when this closes, even if this program crashes.
    stdin: Option<ChildStdin>,
    child: Option<Child>,
    waiting: HashMap<u64, Sender<Value>>,
    last: u64,
    ready: bool,
    leaving: bool,
    error: String,
}

#[derive(Default, Clone)]
pub struct Bridge(Arc<Mutex<Inside>>);

impl Bridge {
    /// Keeps it running until `stop`. It also ends by itself, after being turned off, to start afresh.
    pub fn keep(&self, program: PathBuf, folder: PathBuf) {
        let me = self.clone();
        std::thread::spawn(move || {
            let mut quick = 0;
            loop {
                let began = Instant::now();
                me.run(&program, &folder);
                if me.0.lock().unwrap().leaving {
                    return;
                }
                quick = if began.elapsed() < Duration::from_secs(10) { quick + 1 } else { 0 };
                if quick > 4 {
                    me.0.lock().unwrap().error = "Part of the app keeps stopping. Try installing it again.".into();
                    std::thread::sleep(Duration::from_secs(60));
                }
                std::thread::sleep(Duration::from_millis(400));
            }
        });
    }

    fn run(&self, program: &Path, folder: &Path) {
        let _ = std::fs::create_dir_all(folder);
        let log = folder.join("bridge.log");
        let fresh = std::fs::metadata(&log).map(|m| m.len() > BIGGEST_LOG).unwrap_or(false);
        let log = OpenOptions::new().create(true).write(true).append(!fresh).truncate(fresh).open(log);
        let started = Command::new(program)
            .arg("app")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(log.map(Stdio::from).unwrap_or_else(|_| Stdio::null()))
            .spawn();
        let mut child = match started {
            Ok(child) => child,
            Err(e) => {
                self.0.lock().unwrap().error = format!("Part of the app is missing. Install it again. ({e})");
                return;
            }
        };
        let lines = BufReader::new(child.stdout.take().unwrap());
        {
            let mut me = self.0.lock().unwrap();
            if me.leaving {
                let _ = child.kill();
                return;
            }
            me.stdin = child.stdin.take();
            me.child = Some(child);
        }
        for line in lines.lines().map_while(Result::ok) {
            let Ok(said) = serde_json::from_str::<Value>(&line) else { continue };
            let mut me = self.0.lock().unwrap();
            if said["ready"] == true {
                me.ready = true;
                me.error = said["error"].as_str().unwrap_or("").to_string();
            } else if let Some(who) = said["id"].as_u64().and_then(|id| me.waiting.remove(&id)) {
                let _ = who.send(said);
            }
        }
        let mut me = self.0.lock().unwrap();
        me.ready = false;
        me.stdin = None;
        me.waiting.clear(); // Whoever was waiting finds out at once.
        if let Some(mut child) = me.child.take() {
            drop(me);
            let _ = child.wait();
        }
    }

    pub fn error(&self) -> String {
        self.0.lock().unwrap().error.clone()
    }

    pub fn ask(&self, what: &str, mut fields: Value) -> Result<Value, String> {
        let (tell, told) = channel();
        {
            let mut me = self.0.lock().unwrap();
            if !me.ready {
                return Err("It's still starting. Try again in a moment.".into());
            }
            me.last += 1;
            let id = me.last;
            if !fields.is_object() {
                fields = json!({});
            }
            fields["id"] = json!(id);
            fields["do"] = json!(what);
            me.waiting.insert(id, tell);
            let sent = me.stdin.as_mut().map(|i| writeln!(i, "{fields}").is_ok()).unwrap_or(false);
            if !sent {
                me.waiting.remove(&id);
                return Err("It's still starting. Try again in a moment.".into());
            }
        }
        let said = told.recv_timeout(Duration::from_secs(90)).map_err(|_| "That took too long. Try again.".to_string())?;
        match said["error"].as_str() {
            Some(e) => Err(e.to_string()),
            None => Ok(said["ok"].clone()),
        }
    }

    pub fn stop(&self) {
        let mut me = self.0.lock().unwrap();
        me.leaving = true;
        me.stdin = None;
        let Some(mut child) = me.child.take() else { return };
        drop(me);
        let until = Instant::now() + Duration::from_secs(2);
        while Instant::now() < until {
            if let Ok(Some(_)) = child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}
