#!/usr/bin/env python3
"""
tanaki web dashboard — monitors the Freewrite → Things watcher.
Runs on port 4040. Access at http://tanaki.dev:4040
"""

import json
import logging
import os
import subprocess
import threading
from pathlib import Path

from flask import Flask, jsonify, render_template_string

from processor import LOG_FILE, HISTORY_FILE, is_processed, most_recent_freewrite, process_file

BASE = Path(__file__).parent
PID_FILE = BASE / ".watcher.pid"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[logging.FileHandler(LOG_FILE)],
)

app = Flask(__name__)

_run_lock = threading.Lock()
_run_state = {"running": False, "last_file": None}


def watcher_status() -> dict:
    if not PID_FILE.exists():
        return {"running": False, "pid": None}
    try:
        pid = int(PID_FILE.read_text().strip())
        os.kill(pid, 0)
        return {"running": True, "pid": pid}
    except (OSError, ValueError):
        return {"running": False, "pid": None}


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>tanaki</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');
    body { font-family: 'Inter', sans-serif; }
    .mono { font-family: 'JetBrains Mono', monospace; }
    .log-line { border-left: 2px solid transparent; }
    .log-line.error { border-left-color: #ef4444; color: #fca5a5; }
    .log-line.warn  { border-left-color: #f59e0b; color: #fcd34d; }
    .log-line.info  { color: #a1a1aa; }
    ::-webkit-scrollbar { width: 6px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: #3f3f46; border-radius: 3px; }
    .fade-in { animation: fadeIn 0.3s ease; }
    @keyframes fadeIn { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }
    .pulse-dot { animation: pulse 2s cubic-bezier(0.4,0,0.6,1) infinite; }
    @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.4; } }
  </style>
</head>
<body class="bg-zinc-950 text-zinc-100 min-h-screen">

  <!-- Header -->
  <header class="border-b border-zinc-800/60 px-6 py-4 flex items-center justify-between sticky top-0 bg-zinc-950/90 backdrop-blur z-10">
    <div class="flex items-center gap-3">
      <span class="text-lg font-semibold tracking-tight">tanaki</span>
      <div class="flex items-center gap-1.5">
        <div id="status-dot" class="w-2 h-2 rounded-full bg-zinc-600"></div>
        <span id="status-label" class="text-xs text-zinc-500">checking…</span>
      </div>
    </div>
    <div class="flex items-center gap-2">
      <button id="btn-run" onclick="runNow()"
        class="px-3 py-1.5 rounded-md text-xs font-medium bg-amber-500 hover:bg-amber-400 text-zinc-950 transition-colors disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5">
        <svg id="run-icon" class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M13 10V3L4 14h7v7l9-11h-7z"/></svg>
        <svg id="run-spinner" class="w-3.5 h-3.5 hidden animate-spin" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"/><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8z"/></svg>
        <span id="run-label">Run Now</span>
      </button>
      <div class="w-px h-4 bg-zinc-700"></div>
      <button id="btn-start" onclick="controlWatcher('start')"
        class="px-3 py-1.5 rounded-md text-xs font-medium bg-emerald-600 hover:bg-emerald-500 text-white transition-colors disabled:opacity-40 disabled:cursor-not-allowed">
        Start
      </button>
      <button id="btn-stop" onclick="controlWatcher('stop')"
        class="px-3 py-1.5 rounded-md text-xs font-medium bg-zinc-700 hover:bg-zinc-600 text-zinc-200 transition-colors disabled:opacity-40 disabled:cursor-not-allowed">
        Stop
      </button>
    </div>
  </header>

  <!-- Run banner -->
  <div id="run-banner" class="hidden border-b border-amber-800/40 bg-amber-950/30 px-6 py-2 flex items-center gap-2 text-xs text-amber-300">
    <svg class="w-3.5 h-3.5 animate-spin shrink-0" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"/><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8z"/></svg>
    Processing <span id="banner-filename" class="mono font-medium truncate max-w-sm"></span> — asking Ollama, this takes a few seconds…
  </div>

  <!-- Stats -->
  <div class="grid grid-cols-3 gap-4 p-6">
    <div class="bg-zinc-900 border border-zinc-800 rounded-xl p-4">
      <div class="text-xs text-zinc-500 mb-1 uppercase tracking-wide">Watcher</div>
      <div id="stat-status" class="text-2xl font-semibold">—</div>
    </div>
    <div class="bg-zinc-900 border border-zinc-800 rounded-xl p-4">
      <div class="text-xs text-zinc-500 mb-1 uppercase tracking-wide">Files Today</div>
      <div id="stat-files" class="text-2xl font-semibold">—</div>
    </div>
    <div class="bg-zinc-900 border border-zinc-800 rounded-xl p-4">
      <div class="text-xs text-zinc-500 mb-1 uppercase tracking-wide">Todos Added Today</div>
      <div id="stat-todos" class="text-2xl font-semibold">—</div>
    </div>
  </div>

  <!-- Main content -->
  <div class="px-6 pb-6 grid grid-cols-5 gap-6">

    <!-- Activity feed -->
    <div class="col-span-3">
      <h2 class="text-sm font-medium text-zinc-400 mb-3 flex items-center gap-2">
        Activity
        <span id="activity-count" class="text-xs bg-zinc-800 text-zinc-400 px-1.5 py-0.5 rounded-full"></span>
      </h2>
      <div id="activity-list" class="space-y-3">
        <div class="text-zinc-600 text-sm">No activity yet.</div>
      </div>
    </div>

    <!-- Log -->
    <div class="col-span-2">
      <h2 class="text-sm font-medium text-zinc-400 mb-3">Live Log</h2>
      <div id="log-box"
        class="bg-zinc-900 border border-zinc-800 rounded-xl p-4 h-[520px] overflow-y-auto mono text-xs space-y-0.5">
        <div class="text-zinc-600">Waiting for log…</div>
      </div>
    </div>

  </div>

  <!-- Toast -->
  <div id="toast" class="fixed bottom-6 right-6 hidden bg-zinc-800 border border-zinc-700 text-zinc-200 text-sm px-4 py-2 rounded-lg shadow-xl fade-in"></div>

<script>
const today = new Date().toISOString().slice(0, 10);

function showToast(msg, duration = 3000) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.remove('hidden');
  setTimeout(() => t.classList.add('hidden'), duration);
}

function whenBadge(when) {
  const colors = {
    today:    'bg-emerald-900/60 text-emerald-300 border-emerald-700/50',
    tonight:  'bg-blue-900/60 text-blue-300 border-blue-700/50',
    tomorrow: 'bg-amber-900/60 text-amber-300 border-amber-700/50',
    someday:  'bg-zinc-800 text-zinc-400 border-zinc-700',
    anytime:  'bg-zinc-800 text-zinc-400 border-zinc-700',
  };
  const cls = colors[when] || 'bg-violet-900/60 text-violet-300 border-violet-700/50';
  return `<span class="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium border ${cls}">${when}</span>`;
}

function formatTime(iso) {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatDate(iso) {
  const d = new Date(iso);
  const isToday = iso.startsWith(today);
  if (isToday) return `Today ${formatTime(iso)}`;
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + formatTime(iso);
}

async function updateStatus() {
  const res = await fetch('/api/status');
  const data = await res.json();
  const dot = document.getElementById('status-dot');
  const label = document.getElementById('status-label');
  const statStatus = document.getElementById('stat-status');
  const btnStart = document.getElementById('btn-start');
  const btnStop = document.getElementById('btn-stop');

  if (data.running) {
    dot.className = 'w-2 h-2 rounded-full bg-emerald-500 pulse-dot';
    label.textContent = `running · pid ${data.pid}`;
    label.className = 'text-xs text-emerald-500/80';
    statStatus.textContent = 'Running';
    statStatus.className = 'text-2xl font-semibold text-emerald-400';
    btnStart.disabled = true;
    btnStop.disabled = false;
  } else {
    dot.className = 'w-2 h-2 rounded-full bg-zinc-600';
    label.textContent = 'stopped';
    label.className = 'text-xs text-zinc-500';
    statStatus.textContent = 'Stopped';
    statStatus.className = 'text-2xl font-semibold text-zinc-500';
    btnStart.disabled = false;
    btnStop.disabled = true;
  }
}

async function updateHistory() {
  const res = await fetch('/api/history');
  const entries = await res.json();

  const todayEntries = entries.filter(e => e.processed_at.startsWith(today));
  const todayTodos = todayEntries.reduce((sum, e) => sum + (e.todos || []).length, 0);

  document.getElementById('stat-files').textContent = todayEntries.length;
  document.getElementById('stat-todos').textContent = todayTodos;
  document.getElementById('activity-count').textContent = entries.length;

  const list = document.getElementById('activity-list');
  if (!entries.length) {
    list.innerHTML = '<div class="text-zinc-600 text-sm">No activity yet. Write something in Freewrite!</div>';
    return;
  }

  list.innerHTML = entries.map(e => {
    const isError = e.status === 'error';
    const borderCls = isError ? 'border-red-800/50' : 'border-zinc-800';
    const todos = e.todos || [];

    const todosHtml = todos.length
      ? todos.map(t => `
          <div class="flex items-start gap-2 py-1.5 border-t border-zinc-800/60">
            <svg class="w-3.5 h-3.5 mt-0.5 text-zinc-500 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>
            <span class="text-zinc-300 text-sm flex-1">${t.title}</span>
            ${whenBadge(t.when)}
            ${t.deadline ? `<span class="text-[10px] text-zinc-500 shrink-0">due ${t.deadline}</span>` : ''}
          </div>`).join('')
      : isError
        ? `<div class="text-red-400 text-xs pt-1.5 border-t border-zinc-800/60">${e.error}</div>`
        : `<div class="text-zinc-600 text-xs pt-1.5 border-t border-zinc-800/60">No todos found</div>`;

    return `
      <div class="bg-zinc-900 border ${borderCls} rounded-xl p-4 fade-in">
        <div class="flex items-start justify-between gap-2 mb-2">
          <div>
            <div class="text-zinc-300 text-xs mono truncate max-w-xs">${e.file}</div>
            ${e.preview ? `<div class="text-zinc-500 text-xs mt-0.5 line-clamp-1">${e.preview}</div>` : ''}
          </div>
          <div class="text-[10px] text-zinc-600 shrink-0">${formatDate(e.processed_at)}</div>
        </div>
        ${todosHtml}
      </div>`;
  }).join('');
}

async function updateLog() {
  const res = await fetch('/api/log');
  const data = await res.json();
  const box = document.getElementById('log-box');
  const wasAtBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;

  box.innerHTML = data.lines.map(line => {
    let cls = 'info';
    if (/ERROR/.test(line)) cls = 'error';
    else if (/WARNING/.test(line)) cls = 'warn';
    const escaped = line.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    return `<div class="log-line ${cls} pl-2 leading-5">${escaped}</div>`;
  }).join('') || '<div class="text-zinc-600">No log entries yet.</div>';

  if (wasAtBottom) box.scrollTop = box.scrollHeight;
}

async function controlWatcher(action) {
  const res = await fetch(`/api/${action}`, { method: 'POST' });
  const data = await res.json();
  showToast(data.output.trim() || (action === 'start' ? 'Watcher started.' : 'Watcher stopped.'));
  setTimeout(updateStatus, 800);
}

async function runNow() {
  const btn = document.getElementById('btn-run');
  const icon = document.getElementById('run-icon');
  const spinner = document.getElementById('run-spinner');
  const label = document.getElementById('run-label');
  const banner = document.getElementById('run-banner');
  const bannerFile = document.getElementById('banner-filename');

  // Check what file we'd process first
  const precheck = await fetch('/api/run-status');
  const status = await precheck.json();
  if (!status.file) {
    showToast('No Freewrite files found — open Freewrite and start writing.');
    return;
  }
  if (status.already_processed) {
    showToast(`Already processed ${status.file} — write a new entry in Freewrite first.`);
    return;
  }

  btn.disabled = true;
  icon.classList.add('hidden');
  spinner.classList.remove('hidden');
  label.textContent = 'Running…';
  banner.classList.remove('hidden');
  bannerFile.textContent = status.file;

  try {
    const res = await fetch('/api/run', { method: 'POST' });
    const data = await res.json();

    if (data.error) {
      showToast(`Error: ${data.error}`, 5000);
    } else if (data.todos && data.todos.length > 0) {
      showToast(`✓ Added ${data.todos.length} todo${data.todos.length > 1 ? 's' : ''} from ${data.file}`);
    } else {
      showToast(`No todos found in ${data.file}`);
    }
    await refresh();
  } catch (e) {
    showToast(`Request failed: ${e.message}`, 5000);
  } finally {
    btn.disabled = false;
    icon.classList.remove('hidden');
    spinner.classList.add('hidden');
    label.textContent = 'Run Now';
    banner.classList.add('hidden');
  }
}

async function refresh() {
  await Promise.all([updateStatus(), updateHistory(), updateLog()]);
}

refresh();
setInterval(refresh, 3000);
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/api/status")
def api_status():
    return jsonify(watcher_status())


@app.route("/api/history")
def api_history():
    if not HISTORY_FILE.exists():
        return jsonify([])
    try:
        return jsonify(json.loads(HISTORY_FILE.read_text()))
    except Exception:
        return jsonify([])


@app.route("/api/log")
def api_log():
    if not LOG_FILE.exists():
        return jsonify({"lines": []})
    lines = LOG_FILE.read_text(errors="replace").splitlines()[-80:]
    return jsonify({"lines": lines})


@app.route("/api/start", methods=["POST"])
def api_start():
    result = subprocess.run(
        [str(BASE / "start.sh")], capture_output=True, text=True
    )
    return jsonify({"ok": result.returncode == 0, "output": result.stdout + result.stderr})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    result = subprocess.run(
        [str(BASE / "stop.sh")], capture_output=True, text=True
    )
    return jsonify({"ok": result.returncode == 0, "output": result.stdout + result.stderr})


@app.route("/api/run-status")
def api_run_status():
    """Returns which file would be processed by /api/run."""
    f = most_recent_freewrite()
    name = f.name if f else None
    return jsonify({
        "file": name,
        "running": _run_state["running"],
        "already_processed": is_processed(name) if name else False,
    })


@app.route("/api/run", methods=["POST"])
def api_run():
    """Find the most recently modified Freewrite file and process it now."""
    if not _run_lock.acquire(blocking=False):
        return jsonify({"error": "Already processing a file, please wait."}), 429

    _run_state["running"] = True
    try:
        filepath = most_recent_freewrite()
        if not filepath:
            return jsonify({"error": "No .md files found in ~/Documents/Freewrite/"})
        _run_state["last_file"] = filepath.name
        entry = process_file(filepath)
        return jsonify(entry)
    finally:
        _run_state["running"] = False
        _run_lock.release()


if __name__ == "__main__":
    print("tanaki dashboard → http://tanaki.dev:4040  (or http://localhost:4040)")
    app.run(host="0.0.0.0", port=4040, debug=False, threaded=True)
