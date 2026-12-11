"""Rounds, question formats, scoring rules, preview and emergency controls."""
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QCheckBox, QVBoxLayout)
from reliability import Store, cards, log

DEFAULT = {"correct": 10, "wrong": -5, "bonus": 20, "speed": 5}
TYPES = (("Image identification", "image"), ("Text clues", "clues"),
         ("Multiple choice", "choice"), ("True or false", "truefalse"),
         ("Numerical answer", "number"))


def valid_rules(r):
    return (isinstance(r, dict) and isinstance(r.get("mult"), dict)
            and isinstance(r.get("rounds"), dict)
            and all(isinstance(v, dict) and all(isinstance(v.get(k), int) for k in DEFAULT)
                    for v in r["rounds"].values())
            and all(isinstance(m, (int, float)) for m in r["mult"].values()))


class Competition:
    """Mixed into the host window."""

    def init_competition(self, path):
        self.rules_store = Store(path, valid_rules)
        self.rules, note = self.rules_store.load({"rounds": {}, "mult": {}})
        if note:
            QMessageBox.warning(self, "Recovery", note)
        self.answer_hidden = False

    def build_extras(self, slide_class):
        self.slide_class = slide_class
        form = self.editor.layout()
        self.round_box = QComboBox(editable=True)
        self.type_box = QComboBox()
        for label, key in TYPES:
            self.type_box.addItem(label, key)
        self.lines = QPlainTextEdit(placeholderText="Clues or options, one per line")
        self.lines.setMaximumHeight(90)
        form.insertRow(0, "Round", self.round_box)
        form.insertRow(1, "Format", self.type_box)
        form.insertRow(4, "Clues / options", self.lines)
        self.round_box.currentTextChanged.connect(lambda v: self.extra("round", v))
        self.type_box.currentIndexChanged.connect(
            lambda _: self.extra("type", self.type_box.currentData()))
        self.lines.textChanged.connect(lambda: self.extra("lines", self.lines.toPlainText()))
        col = self.preview.parentWidget().layout()
        row = QHBoxLayout()
        self.button(row, "Preview next (private)", self.peek)
        self.button(row, "Round rules", self.edit_rules)
        col.addLayout(row)
        row = QHBoxLayout()
        self.freeze_btn = QPushButton("Freeze", checkable=True)
        self.freeze_btn.toggled.connect(self.set_freeze)
        row.addWidget(self.freeze_btn)
        self.button(row, "Hide answer", self.hide_answer)
        self.button(row, "Skip question", self.skip)
        self.jump_box = QComboBox()
        row.addWidget(self.jump_box)
        self.button(row, "Jump", self.jump)
        self.button(row, "STOP", self.stop)
        col.addLayout(row)

    # ---------- editor ----------
    def deck_label(self, number, d):
        return f"{number}. [{d.get('round', 'Round 1')}] {d['question'] or 'Untitled'}"

    def extra(self, key, value):
        self.set_field(key, value)
        self.preview_image(self.images.currentRow())

    def show_extras(self):
        d = self.deck() or {}
        widgets = (self.round_box, self.type_box, self.lines)
        for w in widgets:
            w.blockSignals(True)
        self.round_box.clear()
        self.round_box.addItems(list(dict.fromkeys(
            x.get("round", "Round 1") for x in self.decks)))
        self.round_box.setCurrentText(d.get("round", "Round 1"))
        self.type_box.setCurrentIndex(self.type_box.findData(d.get("type", "image")))
        self.lines.setPlainText(d.get("lines", ""))
        for w in widgets:
            w.blockSignals(False)

    # ---------- scoring ----------
    def current_round(self):
        d = self.decks[self.steps[self.pos][0]] if self.running else self.deck()
        return (d or {}).get("round", "Round 1")

    def rule(self):
        return self.rules["rounds"].get(self.current_round(), DEFAULT)

    def score(self, kind):
        row = self.team_list.currentRow()
        if row < 0:
            return
        team, rule = self.teams[row], self.rule()
        base = rule[kind]
        if kind == "correct" and self.speed.isChecked():
            base += rule["speed"]
            self.speed.setChecked(False)
        points = round(base * self.rules["mult"].get(team[0], 1))
        team[1] += points
        log.info("Score %s in %s: %s %+d, total %d", kind, self.current_round(),
                 team[0], points, team[1])
        self.refresh_teams(row)
        if self.scores_up:
            self.show_scores()

    def edit_rules(self):
        name, row = self.current_round(), self.team_list.currentRow()
        rule = self.rules["rounds"].get(name, DEFAULT)
        box = QDialog(self)
        box.setWindowTitle(f"Rules: {name}")
        form = QFormLayout(box)
        spins = {}
        for key in DEFAULT:
            spins[key] = QSpinBox(minimum=-1000, maximum=1000, value=rule[key])
            form.addRow(f"{key.title()} points", spins[key])
        if row >= 0:
            team = self.teams[row][0]
            mult = QDoubleSpinBox(minimum=0.1, maximum=10, singleStep=0.1,
                                  value=self.rules["mult"].get(team, 1))
            form.addRow(f"{team} multiplier (all rounds)", mult)
        ok = QPushButton("Save")
        ok.clicked.connect(box.accept)
        form.addRow(ok)
        if box.exec():
            self.rules["rounds"][name] = {k: s.value() for k, s in spins.items()}
            if row >= 0:
                self.rules["mult"][team] = mult.value()
            self.rules_store.save(self.rules)

    # ---------- private preview ----------
    def next_step(self):
        """Index of the first step of the following deck, or None."""
        deck = self.steps[self.pos][0]
        return next((k for k, s in enumerate(self.steps) if s[0] > deck), None)

    def peek(self):
        if self.running:
            k = self.next_step()
            d = None if k is None else self.decks[self.steps[k][0]]
        else:
            d = self.deck()
        if not d:
            QMessageBox.information(self, "Preview", "There is no next question.")
            return
        rule = self.rules["rounds"].get(d.get("round", "Round 1"), DEFAULT)
        box = QDialog(self)
        box.setWindowTitle("Host preview: not shown to the audience")
        box.resize(720, 450)
        view = self.slide_class()
        view.show_data(heading=f"{d.get('round', 'Round 1')}: {d['question']}",
                       cards=cards(d), revealed=len(cards(d)), body=d["answer"],
                       footer="   ".join(f"{k} {v:+d}" for k, v in rule.items()))
        QVBoxLayout(box).addWidget(view)
        box.show()

    # ---------- emergency ----------
    def set_freeze(self, on):
        slide = self.projector.slide
        slide.frozen = on
        if not on and slide.pending:
            flip, data = slide.pending
            slide.pending = None
            slide.show_data(flip, **data)
        log.info("Presentation %s", "frozen" if on else "unfrozen")

    def hide_answer(self):
        if not self.running or self.steps[self.pos][1] is not None:
            return
        self.answer_hidden = not self.answer_hidden
        data = dict(self.slide_data)
        if self.answer_hidden:
            data.update(body="Answer hidden", image="")
            if not self.paused:
                self.pause()
        self.projector.slide.show_data(**data)
        log.info("Answer %s", "hidden" if self.answer_hidden else "shown")

    def skip(self):
        if self.running:
            k = self.next_step()
            self.timer.stop()
            if k is None:
                self.stop(finished=True)
            else:
                log.info("Question skipped")
                self.pos = k
                self.render_step()

    def jump(self):
        n = self.jump_box.currentIndex()
        if n < 0 or not cards(self.decks[n]):
            return
        if not self.running:
            self.deck_list.setCurrentRow(n)
            self.start()
            return
        if (n, 0) not in self.steps:
            self.first, self.steps = n, self.build_steps(n)
        self.timer.stop()
        self.pos = self.steps.index((n, 0))
        log.info("Jumped to deck %d", n + 1)
        self.render_step()
