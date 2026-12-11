"""Safe storage, backups, event log and media preflight."""
import json, logging, os, sys, time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from PySide6.QtGui import QImageReader

KEEP = 10
log = logging.getLogger("quiz")


def setup_logging(base):
    (base / "logs").mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(base / "logs" / "events.log", maxBytes=1_000_000,
                                  backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    sys.excepthook = lambda *e: log.error("Unhandled error", exc_info=e)


def is_number(v):
    return isinstance(v, (int, float))


def valid_decks(data):
    return isinstance(data, list) and all(
        isinstance(d, dict)
        and all(isinstance(d.get(k), str) for k in ("question", "answer", "answer_image"))
        and is_number(d.get("t")) and is_number(d.get("t2"))
        and isinstance(d.get("images"), list)
        and all(isinstance(i, dict) and isinstance(i.get("file"), str)
                and isinstance(i.get("label"), str) for i in d["images"])
        for d in data)


def valid_teams(data):
    return isinstance(data, list) and all(
        isinstance(t, list) and len(t) == 2 and isinstance(t[0], str)
        and isinstance(t[1], int) for t in data)


def valid_session(s):
    return (isinstance(s, dict)
            and all(isinstance(s.get(k), int) for k in ("first", "deck", "remaining", "screen"))
            and all(isinstance(s.get(k), bool) for k in ("scores", "casting", "auto"))
            and "card" in s and (s["card"] is None or isinstance(s["card"], int)))


def read_json(path, valid):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if valid(data) else None


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)  # atomic: the old file survives a crash


class Store:
    def __init__(self, path, valid):
        self.path, self.valid = path, valid
        self.folder = path.parent / "backups"
        self.folder.mkdir(parents=True, exist_ok=True)

    def backups(self):
        return sorted(self.folder.glob(f"{self.path.stem}-*.json"), reverse=True)

    def save(self, data, minor=False):
        current = read_json(self.path, self.valid)
        if current == data:
            return
        old = self.backups()
        # typing makes many small saves: back those up at most once a minute
        recent = old and time.time() - old[0].stat().st_mtime < 60
        if current is not None and not (minor and recent):  # never back up bad data
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            write_json(self.folder / f"{self.path.stem}-{stamp}.json", current)
            for extra in self.backups()[KEEP:]:
                extra.unlink(missing_ok=True)
        write_json(self.path, data)

    def load(self, default):
        """Return (data, message). message is set if recovery was needed."""
        data = read_json(self.path, self.valid)
        if data is not None:
            return data, None
        if not self.path.exists() and not self.backups():
            return default, None
        name = self.path.name
        if self.path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            os.replace(self.path, self.path.with_name(f"{self.path.stem}.corrupt-{stamp}"))
        for backup in self.backups():
            data = read_json(backup, self.valid)
            if data is not None:
                write_json(self.path, data)
                log.warning("Recovered %s from %s", name, backup.name)
                return data, f"{name} was damaged or missing. Restored {backup.name}."
        log.error("No usable backup for %s", name)
        return default, f"{name} was damaged and no usable backup exists."


def cards(d):
    """Common question model: every format becomes a list of cards."""
    kind = d.get("type", "image")
    if kind == "image":
        return [i["file"] for i in d["images"]]
    if kind == "truefalse":
        return ["text:True", "text:False"]
    if kind == "number":
        return ["text:" + d["question"]] if d["question"].strip() else []
    lines = [x.strip() for x in d.get("lines", "").splitlines() if x.strip()]
    if kind == "choice":
        return [f"text:{chr(65 + i)}. {x}" for i, x in enumerate(lines)]
    return ["text:" + x for x in lines]


def preflight(decks, folder, first=0):
    errors, warnings = [], []

    def check(name, where):
        path = folder / name
        if not path.is_file():
            errors.append(f"{where}: file is missing ({name})")
        elif QImageReader(str(path)).read().isNull():
            errors.append(f"{where}: unsupported or corrupted image ({name})")

    for n, d in enumerate(decks[first:], first + 1):
        deck = f"Deck {n}"
        if not d["question"].strip():
            warnings.append(f"{deck}: no question text")
        if not d["answer"].strip():
            errors.append(f"{deck}: missing answer")
        for key in ("t", "t2"):
            if not 0.5 <= d[key] <= 600:
                errors.append(f"{deck}: {key} must be 0.5 to 600 seconds")
        if not cards(d):
            warnings.append(f"{deck}: no cards, so it will be skipped")
        used = d["images"] if d.get("type", "image") == "image" else []
        for i, item in enumerate(used, 1):
            check(item["file"], f"{deck}, image {i} '{item['label']}'")
        if d["answer_image"]:
            check(d["answer_image"], f"{deck}, answer picture")
    return errors, warnings
