"""Picture quiz engine: host control panel + projection window (PySide6)."""
import json, math, os, re, shutil, sys, uuid
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, QRect, QRectF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import (QColor, QFont, QIcon, QImageReader, QKeySequence,
                           QPainter, QPixmap, QDesktopServices, QPen, QLinearGradient, QShortcut)
from PySide6.QtWidgets import *

BASE = Path(__file__).resolve().parent / "quiz_data"
IMAGES = BASE / "images"
DB = BASE / "quiz.json"
TEAMS = BASE / "teams.json"
SESSION = BASE / "session.json"
from reliability import (Store, log, preflight, read_json, setup_logging,
                         valid_decks, valid_session, valid_teams, write_json)
from competition import Competition
from reliability import cards
THEME = """
QWidget { background:#12141f; color:#e8e9f3; font:10pt 'Segoe UI'; }
QListWidget, QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox {
  background:#1b1e2e; border:1px solid #2d3148; border-radius:8px; padding:6px; }
QListWidget::item { padding:6px; border-radius:6px; }
QListWidget::item:selected { background:#39336f; }
QLineEdit:focus { border-color:#7c6cff; }
QPushButton { background:#252940; border:none; border-radius:8px; padding:8px 12px; }
QPushButton:hover { background:#323757; }
QPushButton#primary { background:#6c5ce7; font-weight:600; }
QPushButton#primary:hover { background:#7c6cff; }
QWidget:disabled { color:#5d617a; }
"""
_cache = {}


def load_pixmap(name):
    if not name:
        return QPixmap()
    if name not in _cache:
        reader = QImageReader(str(IMAGES / name))
        reader.setAutoTransform(True)  # respect phone photo rotation
        _cache[name] = QPixmap.fromImage(reader.read())
    return _cache[name]


def natural_key(path):
    return [int(p) if p.isdigit() else p.lower()
            for p in re.split(r"(\d+)", os.path.basename(path))]


class Slide(QWidget):
    frozen, pending = False, None
    """Card board drawn for both the host preview and the projector."""

    def __init__(self):
        super().__init__()
        self.data, self.flip, self.fraction = {}, 1.0, 0.0
        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=500)
        self.anim.setEasingCurve(QEasingCurve.InOutCubic)
        self.anim.valueChanged.connect(self.set_flip)
        self.setMinimumSize(320, 180)
        self.show_message("Quiz", "Get ready")

    def set_flip(self, value):
        self.flip = value
        self.update()

    def show_data(self, flip=False, **data):
        if self.frozen:
            self.pending = (flip, data)
            return
        self.anim.stop()
        self.data, self.flip, self.fraction = data, 1.0, 0.0
        if flip:
            self.flip = 0.0
            self.anim.start()
        self.update()

    def show_message(self, heading, body, image=""):
        self.show_data(heading=heading, body=body, image=image)

    def paintEvent(self, _):
        d, w, h = self.data, self.width(), self.height()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        glow = QLinearGradient(0, 0, 0, h)
        glow.setColorAt(0, QColor("#1b1f3a"))
        glow.setColorAt(1, QColor("#0d0f1c"))
        p.fillRect(self.rect(), glow)
        m = int(w * 0.04)
        self.text(p, QRect(m, int(h * .02), w - 2 * m, int(h * .14)),
                  d["heading"], h * .06, "#f4f5fb")
        area = QRect(m, int(h * .18), w - 2 * m, int(h * .72))
        body = d.get("body", "")
        pix = load_pixmap(d.get("image", ""))
        if body:
            text_h = int(h * .17) if (d.get("cards") or not pix.isNull()) else area.height()
            top = area.adjusted(0, 0, 0, -text_h)
            if not pix.isNull():
                self.draw_image(p, pix, top)
            elif d.get("cards"):
                self.draw_cards(p, top)
            self.text(p, QRect(m, area.bottom() - text_h, area.width(), text_h),
                      body, h * .1, "#ffc857")
        elif d.get("cards"):
            self.draw_cards(p, area)
        self.text(p, QRect(m, int(h * .9), w - 2 * m, int(h * .07)),
                  d.get("footer", ""), h * .032, "#8d93b8")
        if self.fraction > 0:
            p.fillRect(QRect(0, h - 6, int(w * self.fraction), 6), QColor("#7c6cff"))

    def draw_cards(self, p, area):
        cards, shown = self.data["cards"], self.data["revealed"]
        n, gap = len(cards), max(6, area.width() // 70)
        # pick the column count that gives the biggest 4:3 cards
        cw, cols = max((min((area.width() - gap * (c - 1)) / c,
                            (area.height() - gap * (math.ceil(n / c) - 1))
                            / math.ceil(n / c) * 4 / 3), c) for c in range(1, n + 1))
        ch, rows = cw * .75, math.ceil(n / cols)
        y0 = area.y() + (area.height() - rows * ch - (rows - 1) * gap) / 2
        for i, name in enumerate(cards):
            row, col = divmod(i, cols)
            count = min(cols, n - row * cols)
            x0 = area.x() + (area.width() - count * cw - (count - 1) * gap) / 2
            card = QRectF(x0 + col * (cw + gap), y0 + row * (ch + gap), cw, ch)
            face = i < shown
            p.save()
            if i == shown - 1 and self.flip < 1:
                face = self.flip >= .5
                p.translate(card.center().x(), 0)
                p.scale(max(.02, abs(1 - 2 * self.flip)), 1)
                p.translate(-card.center().x(), 0)
            p.setPen(QPen(QColor("#7c6cff" if face else "#454b80"), 3))
            p.setBrush(QColor("#f4f5fb" if face else "#272c54"))
            p.drawRoundedRect(card, ch * .08, ch * .08)
            inner = card.adjusted(8, 8, -8, -8).toRect()
            if face:
                if name.startswith("text:"):
                    self.text(p, inner, name[5:], ch * .16, "#1b1f3a")
                else:
                    self.draw_image(p, load_pixmap(name), inner)
            else:
                self.text(p, inner, "?", ch * .5, "#ffc857")
                self.text(p, QRect(inner.x(), inner.y(), inner.width(), int(ch * .14)),
                          str(i + 1), ch * .09, "#8d93b8")
            p.restore()

    @staticmethod
    def text(p, rect, value, size, color):
        px, flags = max(8, int(size)), Qt.AlignCenter | Qt.TextWordWrap
        while True:  # shrink until it fits
            font = QFont("Segoe UI")
            font.setPixelSize(px)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            if px <= 8 or rect.contains(p.boundingRect(rect, flags, value)):
                break
            px -= 2
        p.setPen(QColor(color))
        p.drawText(rect, flags, value)

    @staticmethod
    def draw_image(p, pix, area):
        if pix.isNull():
            return
        size = pix.size().scaled(area.size(), Qt.KeepAspectRatio)
        target = QRect(0, 0, size.width(), size.height())
        target.moveCenter(area.center())
        p.drawPixmap(target, pix)


class Projector(QWidget):
    def __init__(self, on_close):
        super().__init__()
        self.on_close = on_close
        self.setWindowTitle("Quiz presentation")
        self.slide = Slide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slide)

    def closeEvent(self, event):
        self.on_close()
        super().closeEvent(event)


class Host(Competition, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Quiz host control panel")
        self.resize(1280, 820)
        IMAGES.mkdir(parents=True, exist_ok=True)
        setup_logging(BASE)
        log.info("Application started")
        self.deck_store = Store(DB, valid_decks)
        self.team_store = Store(TEAMS, valid_teams)
        self.decks = self.load()
        self.steps, self.pos, self.remaining = [], 0, 0
        self.running = self.paused = self.hold = self.scores_up = False
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(lambda: self.go(1))
        self.clock = QTimer(self, interval=50)
        self.clock.timeout.connect(self.tick)
        self.projector = Projector(lambda: self.cast_btn.setText("Cast to screen"))
        self.init_competition(BASE / "rules.json")
        self.build_ui()
        self.build_extras(Slide)
        self.add_shortcuts(self)
        self.add_shortcuts(self.projector)
        QShortcut(QKeySequence("Esc"), self.projector, self.projector.close)
        QShortcut(QKeySequence("F11"), self.projector, self.toggle_full)
        app = QApplication.instance()
        app.screenAdded.connect(lambda _: self.refresh_screens())
        app.screenRemoved.connect(lambda _: self.refresh_screens())
        self.refresh_screens()
        self.refresh_decks(0)
        self.autosave = QTimer(self, interval=1000)
        self.autosave.timeout.connect(self.save_session)
        self.autosave.start()
        QTimer.singleShot(0, self.offer_restore)

    # ---------- storage ----------
    def load(self):
        data, note = self.deck_store.load([])
        if note:
            QMessageBox.warning(self, "Recovery", note)
        return data

    def save(self, minor=False):
        self.deck_store.save(self.decks, minor)

    # ---------- layout ----------
    def button(self, layout, label, slot):
        b = QPushButton(label)
        b.clicked.connect(lambda _=False: slot())
        layout.addWidget(b)
        return b

    def build_ui(self):
        split = QSplitter()
        self.setCentralWidget(split)

        self.left = QWidget()
        left = QVBoxLayout(self.left)
        left.addWidget(QLabel("Decks (played top to bottom)"))
        self.deck_list = QListWidget()
        self.deck_list.currentRowChanged.connect(self.show_deck)
        left.addWidget(self.deck_list)
        self.button(left, "New deck", self.new_deck)
        self.button(left, "Delete deck", self.delete_deck)
        self.button(left, "Move deck up", lambda: self.move_deck(-1))
        self.button(left, "Move deck down", lambda: self.move_deck(1))
        split.addWidget(self.left)

        self.editor = QWidget()
        form = QFormLayout(self.editor)
        self.question, self.answer = QLineEdit(), QLineEdit()
        self.t = QDoubleSpinBox(minimum=0.5, maximum=600, suffix=" s")
        self.t2 = QDoubleSpinBox(minimum=0.5, maximum=600, suffix=" s")
        form.addRow("Question", self.question)
        form.addRow("Answer", self.answer)
        form.addRow("Time per image (t)", self.t)
        form.addRow("Answer time (t2)", self.t2)
        self.question.textEdited.connect(lambda v: self.set_field("question", v))
        self.answer.textEdited.connect(lambda v: self.set_field("answer", v))
        self.t.valueChanged.connect(lambda v: self.set_field("t", v))
        self.t2.valueChanged.connect(lambda v: self.set_field("t2", v))
        self.images = QListWidget()
        self.images.setIconSize(self.images.iconSize().expandedTo(
            QPixmap(80, 60).size()))
        self.images.currentRowChanged.connect(self.preview_image)
        form.addRow(self.images)
        for pair in ((("Upload images", self.upload),
                      ("Remove image", self.remove_image)),
                     (("Move up", lambda: self.move_image(-1)),
                      ("Move down", lambda: self.move_image(1))),
                     (("Set answer picture", self.set_answer_image),
                      ("Clear answer picture",
                       lambda: self.set_answer_image(clear=True)))):
            row = QHBoxLayout()
            for label, slot in pair:
                self.button(row, label, slot)
            form.addRow(row)
        self.answer_pic = QLabel()
        form.addRow(self.answer_pic)
        split.addWidget(self.editor)

        right = QWidget()
        col = QVBoxLayout(right)
        self.preview = Slide()
        col.addWidget(self.preview, 1)
        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        col.addWidget(self.status)
        self.screens = QComboBox()
        col.addWidget(self.screens)
        self.cast_btn = self.button(col, "Cast to screen", self.toggle_cast)
        self.cast_btn.setObjectName("primary")
        self.auto = QCheckBox("Move to the next deck automatically")
        self.auto.setChecked(True)
        col.addWidget(self.auto)
        row = QHBoxLayout()
        self.button(row, "Start from selected deck", self.start).setObjectName("primary")
        self.pause_btn = self.button(row, "Pause", self.pause)
        col.addLayout(row)
        row = QHBoxLayout()
        self.button(row, "Back", lambda: self.go(-1))
        self.button(row, "Next", lambda: self.go(1))
        self.button(row, "Stop", self.stop)
        col.addLayout(row)
        self.button(col, "Reveal answer now", self.reveal_answer)
        row = QHBoxLayout()
        self.button(row, "Check media", lambda: self.check_media(0, False))
        self.button(row, "Open event log", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(BASE / "logs" / "events.log"))))
        col.addLayout(row)
        self.team_list = QListWidget()
        self.team_list.setMaximumHeight(130)
        col.addWidget(self.team_list)
        row = QHBoxLayout()
        self.speed = QCheckBox("Speed bonus")
        row.addWidget(self.speed)
        for label, slot in (("Correct", lambda: self.score("correct")),
                            ("Wrong", lambda: self.score("wrong")),
                            ("Bonus", lambda: self.score("bonus")), ("Add team", self.add_team),
                            ("Remove", self.remove_team), ("Scoreboard", self.toggle_scores)):
            self.button(row, label, slot)
        col.addLayout(row)
        self.teams, note = self.team_store.load([])
        if note:
            QMessageBox.warning(self, "Recovery", note)
        self.refresh_teams()
        col.addWidget(QLabel("Space: pause. Left/Right: back/next. "
                             "Projector window: Esc closes, F11 fullscreen."))
        split.addWidget(right)
        split.setSizes([220, 420, 560])

    def add_shortcuts(self, window):
        for key, slot in (("Space", self.pause), ("Right", lambda: self.go(1)),
                          ("Left", lambda: self.go(-1))):
            QShortcut(QKeySequence(key), window, slot)

    # ---------- deck editing ----------
    def deck(self):
        row = self.deck_list.currentRow()
        return self.decks[row] if 0 <= row < len(self.decks) else None

    def refresh_decks(self, select):
        self.deck_list.blockSignals(True)
        self.deck_list.clear()
        for i, d in enumerate(self.decks, 1):
            self.deck_list.addItem(self.deck_label(i, d))
        row = max(0, min(select, len(self.decks) - 1)) if self.decks else -1
        self.deck_list.setCurrentRow(row)
        self.deck_list.blockSignals(False)
        self.jump_box.clear()
        self.jump_box.addItems([f"Q{i}" for i in range(1, len(self.decks) + 1)])
        self.show_deck()

    def show_deck(self, *_):
        d = self.deck()
        self.editor.setEnabled(d is not None and not self.running)
        for widget, key, empty in ((self.question, "question", ""),
                                   (self.answer, "answer", ""),
                                   (self.t, "t", 3), (self.t2, "t2", 5)):
            widget.blockSignals(True)
            value = d[key] if d else empty
            if isinstance(widget, QLineEdit):
                widget.setText(value)
            else:
                widget.setValue(value)
            widget.blockSignals(False)
        self.refresh_images(0)
        self.show_extras()

    def set_field(self, key, value):
        d = self.deck()
        if d:
            d[key] = value
            if key in ("question", "round"):
                row = self.deck_list.currentRow()
                self.deck_list.item(row).setText(self.deck_label(row + 1, d))
            self.save(minor=True)

    def new_deck(self):
        self.decks.append(dict(question="", answer="", t=3.0, t2=5.0,
                               images=[], answer_image="", type="image", lines="",
                               round=(self.deck() or {}).get("round", "Round 1")))
        self.save()
        self.refresh_decks(len(self.decks) - 1)
        self.question.setFocus()

    def delete_deck(self):
        d = self.deck()
        if d and QMessageBox.question(self, "Delete deck",
                                      "Delete this deck and its images?") == QMessageBox.Yes:
            row = self.deck_list.currentRow()
            for item in d["images"]:
                self.delete_file(item["file"])
            self.delete_file(d["answer_image"])
            self.decks.pop(row)
            self.save()
            self.refresh_decks(row)

    def move_deck(self, step):
        a = self.deck_list.currentRow()
        b = a + step
        if a >= 0 and 0 <= b < len(self.decks):
            self.decks[a], self.decks[b] = self.decks[b], self.decks[a]
            self.save()
            self.refresh_decks(b)

    # ---------- images ----------
    def pick_files(self, multiple=True):
        pattern = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"
        if multiple:
            return QFileDialog.getOpenFileNames(self, "Choose images", "", pattern)[0]
        path = QFileDialog.getOpenFileName(self, "Choose image", "", pattern)[0]
        return [path] if path else []

    def import_file(self, path):
        if not QImageReader(path).canRead():
            QMessageBox.warning(self, "Skipped", f"Not a readable image:\n{path}")
            return None
        name = uuid.uuid4().hex + Path(path).suffix.lower()
        shutil.copy(path, IMAGES / name)
        return name

    def delete_file(self, name):
        if name:
            _cache.pop(name, None)
            # the file stays on disk so that old backups can be restored

    def upload(self):
        d = self.deck()
        if not d:
            return
        # new files are appended in filename order: 1, 2, ... 10
        for path in sorted(self.pick_files(), key=natural_key):
            name = self.import_file(path)
            if name:
                d["images"].append({"file": name, "label": os.path.basename(path)})
        self.save()
        self.refresh_images(len(d["images"]) - 1)

    def refresh_images(self, select):
        self.images.blockSignals(True)
        self.images.clear()
        d = self.deck()
        items = d["images"] if d else []
        for i, item in enumerate(items, 1):
            self.images.addItem(QListWidgetItem(
                QIcon(load_pixmap(item["file"])), f"{i}. {item['label']}"))
        if items:
            self.images.setCurrentRow(max(0, min(select, len(items) - 1)))
        self.images.blockSignals(False)
        has_answer = bool(d and d["answer_image"])
        self.answer_pic.setText("Answer picture: set" if has_answer
                                else "Answer picture: none (optional)")
        if not self.running:
            self.preview_image(self.images.currentRow())

    def preview_image(self, row):
        d = self.deck()
        if self.running:
            return
        if d and cards(d):
            self.preview.show_data(heading=d["question"] or "Untitled",
                                   cards=cards(d),
                                   revealed=row + 1 if row >= 0 else len(cards(d)), footer="Preview")
        else:
            self.preview.show_message("Preview", "Add a deck and upload images")

    def remove_image(self):
        d, row = self.deck(), self.images.currentRow()
        if d and row >= 0:
            self.delete_file(d["images"].pop(row)["file"])
            self.save()
            self.refresh_images(row)

    def move_image(self, step):
        d, a = self.deck(), self.images.currentRow()
        b = a + step
        if d and a >= 0 and 0 <= b < len(d["images"]):
            d["images"][a], d["images"][b] = d["images"][b], d["images"][a]
            self.save()
            self.refresh_images(b)

    def set_answer_image(self, clear=False):
        d = self.deck()
        if not d:
            return
        name = ""
        if not clear:
            files = self.pick_files(multiple=False)
            name = self.import_file(files[0]) if files else None
            if not name:
                return
        self.delete_file(d["answer_image"])
        d["answer_image"] = name
        self.save()
        self.refresh_images(self.images.currentRow())

    # ---------- casting ----------
    def refresh_screens(self):
        self.screens.clear()
        for i, s in enumerate(QApplication.screens(), 1):
            g = s.geometry()
            self.screens.addItem(f"Screen {i}: {s.name()} ({g.width()}x{g.height()})")
        self.screens.setCurrentIndex(self.screens.count() - 1)

    def toggle_cast(self):
        if self.projector.isVisible():
            self.projector.close()
            return
        screens = QApplication.screens()
        screen = screens[max(0, self.screens.currentIndex())]
        self.projector.setScreen(screen)
        if len(screens) > 1:
            self.projector.setGeometry(screen.geometry())
            self.projector.showFullScreen()
        else:  # one screen: stay windowed so the controls remain reachable
            self.projector.resize(960, 540)
            self.projector.showNormal()
        self.cast_btn.setText("Stop casting")

    def toggle_full(self):
        if self.projector.isFullScreen():
            self.projector.showNormal()
        else:
            self.projector.showFullScreen()

    # ---------- playback ----------
    def start(self):
        first = max(0, self.deck_list.currentRow())
        if not self.check_media(first):
            return
        self.steps = self.build_steps(first)
        if not self.steps:
            QMessageBox.information(self, "Nothing to play",
                                    "Upload images to at least one deck first.")
            return
        self.running, self.paused, self.pos = True, False, 0
        self.first, self.last_deck = first, None
        log.info("Competition started at deck %d", first + 1)
        self.left.setEnabled(False)
        self.editor.setEnabled(False)
        self.pause_btn.setText("Pause")
        self.clock.start()
        self.render_step()

    def render_step(self):
        n, i = self.steps[self.pos]
        d = self.decks[n]
        if n != self.last_deck:
            log.info("Deck changed to %d: %s", n + 1, d["question"])
            self.last_deck = n
        if i is None:
            log.info("Answer revealed for deck %d", n + 1)
        elif i:
            log.info("Deck %d: card %d revealed", n + 1, i)
        self.deck_list.setCurrentRow(n)
        title = f"Question {n + 1}: {d['question']}" if d["question"] else f"Question {n + 1}"
        data = dict(heading=f"{d.get('round', 'Round 1')}  ·  {title}", cards=cards(d))
        if i is None:
            data.update(revealed=len(cards(d)), body=d["answer"] or "(no answer entered)",
                        image=d["answer_image"], footer="Answer")
        else:
            data.update(revealed=i, footer=f"{i} of {len(cards(d))} cards revealed")
        self.scores_up = self.answer_hidden = False
        self.slide_data = data
        for view in (self.preview, self.projector.slide):
            view.show_data(flip=bool(i), **data)
        self.total = self.remaining = max(500, int((d["t2"] if i is None else d["t"]) * 1000))
        self.hold = i is None and not self.auto.isChecked()
        if not self.paused and not self.hold:
            self.timer.start(self.remaining)
        self.tick()
        self.save_session()

    def reveal_answer(self):
        if self.running:
            deck = self.steps[self.pos][0]
            self.timer.stop()
            self.pos = self.steps.index((deck, None))
            self.render_step()

    def go(self, step):
        if not self.running:
            return
        self.timer.stop()
        pos = max(0, self.pos + step)
        if pos >= len(self.steps):
            self.stop(finished=True)
            return
        self.pos = pos
        self.render_step()

    def pause(self):
        if not self.running or self.hold:
            return
        self.paused = not self.paused
        if self.paused:
            self.remaining = max(0, self.timer.remainingTime())
            self.timer.stop()
        else:
            self.timer.start(self.remaining)
        self.pause_btn.setText("Resume" if self.paused else "Pause")
        log.info("Competition %s", "paused" if self.paused else "resumed")
        self.tick()
        self.save_session()

    def tick(self):
        if not self.running:
            return
        d = self.decks[self.steps[self.pos][0]]
        ms = self.remaining if self.paused else max(0, self.timer.remainingTime())
        state = "Paused" if self.paused else "Playing"
        if self.hold:
            state, ms = "Waiting for Next", 0
        for view in (self.preview, self.projector.slide):
            if view.frozen:
                continue
            view.fraction = 0 if self.scores_up else ms / self.total
            view.update()
        self.status.setText(f"{state}: {ms / 1000:.1f} s left. Answer (host only): {d['answer']}")

    def stop(self, finished=False):
        self.timer.stop()
        self.clock.stop()
        self.freeze_btn.setChecked(False)
        if self.running:
            log.info("Competition %s", "finished" if finished else "stopped")
            SESSION.unlink(missing_ok=True)
        self.running = self.paused = False
        self.left.setEnabled(True)
        self.pause_btn.setText("Pause")
        self.status.setText("Quiz finished" if finished else "Stopped")
        self.show_deck()
        self.scores_up = False
        slide = ("Quiz", "Thank you for playing!" if finished else "Please wait")
        self.projector.slide.show_message(*slide)
        if finished:
            self.preview.show_message(*slide)

    # ---------- teams ----------
    def refresh_teams(self, row=0):
        self.team_list.clear()
        for name, score in self.teams:
            self.team_list.addItem(f"{name}:  {score}")
        self.team_list.setCurrentRow(min(row, len(self.teams) - 1))
        self.team_store.save(self.teams)

    def add_team(self):
        name, ok = QInputDialog.getText(self, "New team", "Team name")
        if ok and name.strip():
            self.teams.append([name.strip(), 0])
            log.info("Team added: %s", name.strip())
            self.refresh_teams(len(self.teams) - 1)

    def remove_team(self):
        row = self.team_list.currentRow()
        if row >= 0 and QMessageBox.question(self, "Remove team", "Remove this team?") == QMessageBox.Yes:
            log.info("Team removed: %s, score %s", *self.teams.pop(row))
            self.refresh_teams(row)

    def show_scores(self):
        ranked = sorted(self.teams, key=lambda t: -t[1])
        body = "\n".join(f"{i}.  {n}    {v}" for i, (n, v) in enumerate(ranked, 1))
        self.scores_up = True
        self.projector.slide.show_message("Scoreboard", body or "No teams yet")

    def toggle_scores(self):
        if not self.scores_up:
            if self.running and not self.paused:
                self.pause()
            self.show_scores()
            return
        self.scores_up = False
        if self.running:
            self.projector.slide.show_data(**self.slide_data)
        else:
            self.projector.slide.show_message("Quiz", "Get ready")

    def closeEvent(self, event):
        if self.running and QMessageBox.question(
                self, "Quit", "A competition is running. Quit? "
                "You can restore it next time.") != QMessageBox.Yes:
            event.ignore()
            return
        self.save_session()
        self.autosave.stop()
        self.projector.close()
        log.info("Application closed")
        super().closeEvent(event)

    # ---------- reliability ----------
    def build_steps(self, first):
        # per deck: all hidden (0), reveals 1..n, then the answer (None)
        return [(n, i) for n, d in enumerate(self.decks) if n >= first and cards(d)
                for i in [*range(len(cards(d)) + 1), None]]

    def check_media(self, first=0, starting=True):
        _cache.clear()
        errors, warnings = preflight(self.decks, IMAGES, first)
        log.info("Preflight: %d errors, %d warnings", len(errors), len(warnings))
        report = [f"ERROR  {e}" for e in errors] + [f"Warning  {w}" for w in warnings]
        for line in report:
            log.info("Preflight %s", line)
        if starting and not errors:
            return True
        box = QDialog(self)
        box.setWindowTitle("Preflight report")
        box.resize(640, 400)
        layout = QVBoxLayout(box)
        view = QPlainTextEdit("\n".join(report) or "All checks passed.")
        view.setReadOnly(True)
        layout.addWidget(view)
        ok = QDialogButtonBox.Close
        buttons = QDialogButtonBox(ok)
        buttons.rejected.connect(box.reject)
        if starting:
            anyway = buttons.addButton("Start anyway", QDialogButtonBox.AcceptRole)
            anyway.setAutoDefault(False)
            buttons.accepted.connect(box.accept)
        layout.addWidget(buttons)
        return box.exec() == QDialog.Accepted

    def save_session(self):
        if not self.running:
            return
        n, i = self.steps[self.pos]
        ms = self.remaining if self.paused or self.hold else max(0, self.timer.remainingTime())
        try:
            write_json(SESSION, dict(
                first=self.first, deck=n, card=i, remaining=ms, scores=self.scores_up,
                casting=self.projector.isVisible(), screen=self.screens.currentIndex(),
                auto=self.auto.isChecked()))
        except OSError:
            log.exception("Could not save the session")

    def offer_restore(self):
        saved = read_json(SESSION, valid_session)
        steps = self.build_steps(saved["first"]) if saved else []
        step = (saved["deck"], saved["card"]) if saved else None
        if step not in steps or QMessageBox.question(
                self, "Restore session",
                f"Restore the unfinished competition at deck {step[0] + 1}?") != QMessageBox.Yes:
            SESSION.unlink(missing_ok=True)
            return
        self.steps, self.first, self.pos = steps, saved["first"], steps.index(step)
        self.running, self.paused, self.last_deck = True, True, None
        self.auto.setChecked(saved["auto"])
        self.left.setEnabled(False)
        self.editor.setEnabled(False)
        self.pause_btn.setText("Resume")
        self.screens.setCurrentIndex(min(saved["screen"], self.screens.count() - 1))
        if saved["casting"]:
            self.toggle_cast()
        self.clock.start()
        self.render_step()
        self.remaining = min(saved["remaining"], self.total)
        if saved["scores"]:
            self.show_scores()
        self.tick()
        self.save_session()
        log.info("Session restored (paused)")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(THEME)
    window = Host()
    window.show()
    sys.exit(app.exec())
