#!/usr/bin/env python3
"""Watches ~/Documents/Freewrite/ for new .md files and pushes todos to Things 3."""

import logging
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from processor import LOG_FILE, process_file

WATCH_DIR = Path.home() / "Library/Containers/app.humansongs.freewrite/Data/Documents/Freewrite"
# How long to ignore further events on the same file after processing it (seconds)
COOLDOWN = 300

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[logging.FileHandler(LOG_FILE)],
)
log = logging.getLogger(__name__)


class FreewriteHandler(FileSystemEventHandler):
    def __init__(self):
        super().__init__()
        self._processed: dict[str, float] = {}  # filepath -> last processed time

    def _should_process(self, path: Path) -> bool:
        key = str(path)
        last = self._processed.get(key, 0)
        if time.time() - last < COOLDOWN:
            log.info("Skipping %s (cooldown, processed %.0fs ago)", path.name, time.time() - last)
            return False
        return True

    def _handle(self, path: Path) -> None:
        if path.suffix.lower() != ".md":
            return
        if not self._should_process(path):
            return
        self._processed[str(path)] = time.time()
        time.sleep(1.5)  # let the file finish writing
        process_file(path)

    def on_created(self, event):
        if not event.is_directory:
            self._handle(Path(event.src_path))

    def on_moved(self, event):
        if not event.is_directory:
            self._handle(Path(event.dest_path))


def main():
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    log.info("=== Freewrite → Things watcher starting ===")
    log.info("Watching: %s", WATCH_DIR)

    observer = Observer()
    observer.schedule(FreewriteHandler(), str(WATCH_DIR), recursive=False)
    observer.start()
    log.info("Observer running.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
    log.info("=== Watcher stopped ===")


if __name__ == "__main__":
    main()
