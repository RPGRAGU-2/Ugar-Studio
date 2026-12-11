# Picture Quiz Engine

A desktop quiz app for competitions, built with Python and PySide6. The host runs everything from a control panel while the audience sees a presentation screen where "?" cards flip open one by one.

## Features

- Decks with a question, an answer and an optional answer picture
- Ordered images shown side by side as numbered cards
- Separate timing per deck: `t` per card and `t2` for the answer
- Presentation window for a projector or second monitor
- Team scoreboard, countdown bar and dark theme
- Automatic or host-controlled move to the next deck

## Requirements

- Python 3 (3.10 or newer recommended), added to PATH
- Internet access on the first run, to install PySide6

## Running

**Windows:** double-click `run_quiz.bat`. The first run creates a `.venv` folder and installs PySide6.

**macOS / Linux:**

```bash
python3 -m venv .venv
.venv/bin/pip install PySide6
.venv/bin/python quiz.py
```

## Creating a quiz

1. Click **New deck** and enter the question and answer.
2. Set the card time (`t`) and answer time (`t2`).
3. Click **Upload images**. Each batch is added in filename order (1, 2, … 10).
4. Use **Move up** / **Move down** to reorder images or decks.

Changes save automatically.

## Presenting

1. Connect the projector. On Windows, press **Win+P** and choose **Extend**.
2. Choose the screen in the control panel and click **Cast to screen**.
3. Select the first deck and click **Start from selected deck**.

Each deck starts with all cards hidden, reveals one every `t` seconds, then shows the answer for `t2` seconds. Decks without images are skipped. Editing decks is locked while the quiz runs.

With only one screen, the presentation opens as a normal window.

Turn off **Move to the next deck automatically** to stay on each answer until you click **Next**.

## Rounds and scoring

Give each question a round and a format. **Round rules** sets that round's points and the selected team's multiplier. Select a team, then click **Correct**, **Wrong** or **Bonus**. `competition.py` must stay beside `quiz.py`.

## Shortcuts

| Key | Action |
|---|---|
| Space | Pause / resume |
| Right | Next step |
| Left | Previous step |
| Esc | Close the presentation window |
| F11 | Toggle fullscreen (presentation window) |

## Project files

```
quiz_engine/
├── quiz.py         # application
├── run_quiz.bat    # Windows launcher
├── README.md
└── quiz_data/      # created on first run
    ├── quiz.json   # decks
    ├── teams.json  # teams and scores
    └── images/     # copies of uploaded images
```

To back up or move your quiz, copy the `quiz_data` folder.

## Troubleshooting

- **Python was not found:** install it from python.org and tick "Add python.exe to PATH".
- **Setup fails:** check your internet connection, delete `.venv` and run again.
- **Audience sees the control panel:** the display is set to Duplicate; switch to Extend.

## Reliability

- The last 10 versions of decks and teams are kept in `quiz_data/backups/`; damaged files are restored automatically.
- After an unexpected close, the app offers to restore the competition, paused.
- Media is checked before every start (or with **Check media**).
- Events are logged to `quiz_data/logs/events.log`.
- `reliability.py` must stay beside `quiz.py`. Removed images stay in `quiz_data/images/` so backups remain usable.
