#!/usr/bin/env python3
"""Shared todo extraction + Things push logic used by both the watcher and web server."""

import json
import logging
import re
import subprocess
import time
import urllib.request
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

BASE_DIR = Path(__file__).parent
LOG_FILE = BASE_DIR / "log.txt"
HISTORY_FILE = BASE_DIR / "history.json"
PROCESSED_FILE = BASE_DIR / "processed.json"
THINGS_TAG = "tanaki"
OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.2:latest"

log = logging.getLogger(__name__)

EXTRACT_PROMPT = """\
Today's date is {today}.

Read the freewrite entry below and extract every actionable todo — both explicit ones
(markdown checkboxes like `- [ ] ...`) and any tasks clearly implied by the text
(e.g. "I need to call the dentist", "should email Sarah about the proposal").

For each todo return a JSON object in this exact shape:
{{
  "title": "short, clear task title",
  "notes": "any extra context from the entry (optional, can be empty string)",
  "when": "today | tonight | tomorrow | someday | YYYY-MM-DD",
  "deadline": "YYYY-MM-DD or empty string"
}}

Rules for `when`:
- "today"     → task must happen today (urgent, no specific time)
- "tonight"   → task is for this evening
- "tomorrow"  → explicit next-day mention
- specific future date mentioned → use that date as "YYYY-MM-DD"
- default when no timing cue → "someday"

Return ONLY a JSON array of these objects, no markdown fences, no commentary.
If there are no todos, return an empty array [].

Entry:
\"\"\"{entry}\"\"\"
"""

_VALID_WHEN = {"today", "tonight", "tomorrow", "someday", "anytime"}
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def is_processed(filename: str) -> bool:
    if not PROCESSED_FILE.exists():
        return False
    try:
        return filename in json.loads(PROCESSED_FILE.read_text())
    except Exception:
        return False


def mark_processed(filename: str) -> None:
    processed = []
    if PROCESSED_FILE.exists():
        try:
            processed = json.loads(PROCESSED_FILE.read_text())
        except Exception:
            pass
    if filename not in processed:
        processed.append(filename)
    PROCESSED_FILE.write_text(json.dumps(processed, indent=2))


def sanitize_when(raw: str) -> str:
    for token in re.split(r"[|,/\s]+", raw.strip()):
        token = token.strip().lower()
        if token in _VALID_WHEN:
            return token
        if _DATE_RE.match(token):
            return token
    return "someday"


def load_history() -> list:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text())
        except Exception:
            return []
    return []


def append_history(entry: dict) -> None:
    entries = load_history()
    entries.insert(0, entry)
    HISTORY_FILE.write_text(json.dumps(entries[:500], indent=2))


def add_to_things(title: str, notes: str, when: str, deadline: str) -> None:
    when = sanitize_when(when)
    params = f"title={quote(title)}&tags={quote(THINGS_TAG)}"
    if notes:
        params += f"&notes={quote(notes)}"
    if when:
        params += f"&when={quote(when)}"
    if deadline:
        params += f"&deadline={quote(deadline)}"
    subprocess.run(["open", f"things:///add?{params}"], check=True)
    log.info("  → Things: %s  [when=%s, deadline=%s]", title, when or "-", deadline or "-")


def process_file(filepath: Path) -> dict:
    """Process a freewrite file, push todos to Things, record history. Returns the history entry."""
    if is_processed(filepath.name):
        log.info("Skipping %s — already processed", filepath.name)
        return {"status": "already_processed", "file": filepath.name}

    log.info("Processing: %s", filepath.name)
    entry = {
        "id": str(uuid.uuid4()),
        "file": filepath.name,
        "processed_at": datetime.now().isoformat(),
        "preview": "",
        "todos": [],
        "status": "ok",
        "error": None,
    }

    try:
        content = filepath.read_text(encoding="utf-8").strip()
    except Exception as e:
        log.error("Could not read %s: %s", filepath, e)
        entry.update(status="error", error=str(e))
        append_history(entry)
        return entry

    if not content:
        log.info("File is empty, skipping.")
        entry.update(status="empty")
        return entry

    entry["preview"] = content[:120].replace("\n", " ")
    prompt = EXTRACT_PROMPT.format(today=date.today().isoformat(), entry=content)

    try:
        payload = json.dumps({
            "model": OLLAMA_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }).encode()
        req = urllib.request.Request(
            OLLAMA_URL, data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = json.loads(resp.read())["message"]["content"].strip()
    except Exception as e:
        log.error("Ollama error: %s", e)
        entry.update(status="error", error=str(e))
        append_history(entry)
        return entry

    try:
        todos = json.loads(raw)
    except json.JSONDecodeError as e:
        log.error("JSON parse error: %s — raw: %s", e, raw)
        entry.update(status="error", error=f"JSON parse error: {e}")
        append_history(entry)
        return entry

    # Mark processed now — Ollama succeeded, don't re-run even if Things push partly fails
    mark_processed(filepath.name)

    if not todos:
        log.info("No todos found in %s", filepath.name)
        append_history(entry)
        return entry

    log.info("Found %d todo(s) in %s", len(todos), filepath.name)
    added = []
    for todo in todos:
        try:
            when = sanitize_when(todo.get("when", "someday"))
            add_to_things(
                title=todo.get("title", ""),
                notes=todo.get("notes", ""),
                when=when,
                deadline=todo.get("deadline", ""),
            )
            added.append({**todo, "when": when})
        except Exception as e:
            log.error("Failed to add '%s' to Things: %s", todo.get("title"), e)

    entry["todos"] = added
    append_history(entry)
    time.sleep(0.3 * len(added))
    return entry


def most_recent_freewrite() -> Path | None:
    """Return the most recently modified .md file in the Freewrite folder."""
    watch_dir = Path.home() / "Library/Containers/app.humansongs.freewrite/Data/Documents/Freewrite"
    files = list(watch_dir.glob("*.md"))
    if not files:
        return None
    return max(files, key=lambda f: f.stat().st_mtime)
