<div align="center">

<a href="docs/assets/demo.mp4"><img src="docs/assets/demo.webp" alt="JarvisDive demo video: say hey jarvis, and it acts while you are still speaking" width="860"></a>

<sub><a href="docs/assets/demo.mp4">Watch with sound</a></sub>

[![License: MIT](https://img.shields.io/badge/license-MIT-4ADE80)](LICENSE)
![Platform: Windows 10 and 11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)
![On-device clause model](https://img.shields.io/badge/clause%20model-1.42M%20params%2C%20on%20device-F5B942)
[![Stars](https://img.shields.io/github/stars/aarsantrital-lab/JarvisDive?style=flat)](https://github.com/aarsantrital-lab/JarvisDive/stargazers)
[![Last commit](https://img.shields.io/github/last-commit/aarsantrital-lab/JarvisDive)](https://github.com/aarsantrital-lab/JarvisDive/commits/main)

[Demo](#see-it) · [Agent setup](#set-it-up-with-your-coding-agent) · [Get started](#get-started) · [What to say](#what-to-say) · [How it works](#how-it-works) · [Privacy](#privacy) · [Contributing](#contributing)

</div>

> [!WARNING]
> JarvisDive is early and changing fast. It is built and tested on one Windows 10 laptop, and it controls your real mouse and keyboard.

JarvisDive is a voice-first assistant for daily use and study. Say **"hey jarvis"**, then talk normally. It runs each clause as soon as you finish it, checks what happened on screen, and asks before anything it can't take back.

## Highlights

| | |
|---|---|
| **In-house clause model** | A 1.42M-parameter intent classifier trained for this project. Runs on your CPU through ONNX. |
| **Local-first router** | Most commands never reach a language model. |
| **Clause-by-clause execution** | "Open YouTube, search lofi and play the first one" runs step by step while you speak. |
| **Sees the screen** | Clicks by name or position, and numbers everything when a name isn't enough. |
| **Dynamic Island** | Live timers, music and volume. Hover to open controls. |
| **Works offline** | An on-device recognizer takes over when Deepgram can't be reached. |
| **Asks first** | Sending, deleting, buying and shutting down wait for your yes. |
| **Free to run** | Free tiers and credits, with fallbacks when a provider is down. |

## See it

<div align="center">

<img src="docs/assets/island.png" alt="The island: compact with a timer and music, and opened with controls" width="760">

<sub>The island, compact and open (classic and Pixel styles)</sub>

<img src="docs/assets/today.png" alt="The Today window with timers, to-dos, reminders, notes and shopping" width="640">

<sub>"open my planner"</sub>

</div>

## Set it up with your coding agent

Paste this into Kiro, Claude Code, Codex, Cursor or any agent that can run commands on your Windows PC:

```text
Set up JarvisDive from https://github.com/aarsantrital-lab/JarvisDive on this Windows PC.
Read AGENTS.md in the repository first and follow it. Ask me for API keys when you need them,
never print them, and tell me how to start it when you're done.
```

The agent follows [AGENTS.md](AGENTS.md).

## Get started

You need Windows 10 or 11, Python 3.12, a microphone and a free [Deepgram](https://console.deepgram.com) key for voice.

```powershell
git clone https://github.com/aarsantrital-lab/JarvisDive
cd JarvisDive
copy .env.example .env    # add your keys here, or use the setup window
.\start.cmd               # first run creates .venv and installs everything
```

Optional, for voice without internet (about 36 MB, once):

```powershell
.venv\Scripts\python -m jarvis.adapters.stt_vosk
```

| Key | What it's for | Needed? |
|---|---|---|
| `DEEPGRAM_API_KEY` | Speech to text | For online voice |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `FREELLMAPI_API_KEY` | Planner and answers | Any one |
| `HAI_API_KEY` | Finding things on screen by sight | Optional |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | Mail | Optional |

| Hotkey | Action |
|---|---|
| Ctrl+Alt+Space | Spotlight (type instead of talking) |
| Ctrl+Alt+X | Stop everything |
| Ctrl+Alt+M | Mute the mic |

## What to say

| For | Try |
|---|---|
| Apps and windows | "open notepad and spotify" · "snap left" · "close this" · "move this to the other screen" |
| Web | "open Wikipedia and search for Iron Man" · "click the second video" · "copy the link" |
| Clicking anything | "click subscribe" · "show numbers", then "seven" |
| YouTube | "set YouTube volume to 30%" · "turn on captions" · "skip forward 10 seconds" |
| Your day | "set a timer for an hour and a half" · "remind me to call mom at 6 pm" · "open my planner" |
| Study | "quiz me on this page" · "start a pomodoro" · "teach me osmosis" |
| PC | "volume up by 20" · "check my internet" · "why is my laptop slow" · "open my latest download" |
| Itself | "christmas theme" · "use the pill notch" · "hands free mode" · "restart jarvis" |

Full list: [docs/COMMANDS.md](docs/COMMANDS.md). Or say "what can you do".

## How it works

```mermaid
flowchart LR
    A["Wake word (on device)"] --> B["Speech to text<br>Deepgram, or Vosk offline"]
    B --> C["Clause segmenter"]
    C --> D{"Rules"}
    D -- match --> H["Executor"]
    D -- miss --> E{"Clause model<br>(on device)"}
    E -- confident --> H
    E -- unsure or complex --> F["LLM planner<br>with fallbacks"]
    F --> G["Plan validator"]
    G --> H
    H --> I["Check the screen"]
    I --> J["Island: status and live activity"]
```

One command, clause by clause:

```mermaid
sequenceDiagram
    participant You
    participant Ears as Speech to text
    participant Router
    participant PC as Your PC
    You->>Ears: "open Wikipedia and search for Iron Man..."
    Ears->>Router: clause 1: open Wikipedia
    Router->>PC: open the site (rules, no model)
    You->>Ears: "...and click the first result"
    Ears->>Router: clause 2: search for Iron Man
    Router->>PC: use the page's own search box
    PC-->>Router: the address changed, so it worked
    Ears->>Router: clause 3: click the first result
    Router->>PC: click, then check again
    PC-->>You: done
```

Clicking by name tries the cheapest way first:

```mermaid
flowchart LR
    S["click 'subscribe'"] --> U{"Accessibility tree"}
    U -- found --> K["Click and verify"]
    U -- no --> O{"Local OCR"}
    O -- found --> K
    O -- no --> V{"Vision model<br>(redacted screenshot)"}
    V -- verified by hover --> K
    V -- not sure --> N["Number everything,<br>you say a number"]
```

### The clause model

It sorts each clause into one of 33 intents, including "not finished yet" and "nothing to do", so the assistant knows when to wait.

| | |
|---|---|
| Parameters | 1.42M |
| Training clauses | 467,594 |
| Test accuracy | 99.94% |
| Hard, unseen English | 71.4% |
| Inference | under 1 ms per clause on a Ryzen 5 PRO 4650U |

The hard-set number is why the model doesn't work alone: below its confidence threshold, the clause goes to the planner or JarvisDive asks you. The training data and notebook are not in this repository yet.

### The router

1. **Rules** handle known phrasings, including common mishearings. A corrected spelling can never trigger a risky action.
2. **The clause model** handles other wordings when it is confident and clearly ahead of its second guess.
3. **The planner** handles long or multi-step requests. Its plan is validated before anything runs.

On a set of 244 phrasings, the rules and local model get 238 right without any language model (`tests/router_eval.py`).

## Privacy

| Data | Where it goes |
|---|---|
| Wake word, clause model, rules | Stay on your laptop |
| Audio after the wake word | Deepgram, or nowhere when offline speech is used |
| Questions and requests the router can't handle | Planner, with the window title and control names |
| Screenshots | H Company, only when a target can't be found by name or you ask about the screen |
| Passwords, API keys, one-time codes | Removed before anything is sent |
| `soul.md` (how it talks), `memory.md` (facts about you) | Never committed to git; sent with questions |

In hands-free mode, speech that doesn't sound like a command is ignored.

## Troubleshooting

| Problem | Try |
|---|---|
| "No internet" or `getaddrinfo failed` | Say or type "check my internet". If DNS fails, set Windows DNS to `1.1.1.1`. |
| No voice at all | Check the mic bar in Setup, and the Deepgram key. Typing with Ctrl+Alt+Space still works. |
| It can't find something to click | Say "show numbers", then the number. |
| Something is stuck | Ctrl+Alt+X, or say "restart jarvis". |
| Anything else | `.venv\Scripts\python -m jarvis doctor` and `data\jarvis.log`. |

## Repository

| Path | Contents |
|---|---|
| `jarvis/` | Router, pipeline, executor, screen control and UI |
| `jarvis/features/` | Voice features |
| `jarvis/adapters/` | Wake word, speech, intent, planner, vision and OCR providers |
| `jarvis/island.py` | The Dynamic Island |
| `jarvis/games/` | Chess (against computers only) and 2048 |
| `config/` | Models, settings and speech vocabulary |
| `clause_model_v6.onnx` | The clause model (labels in `labels_v6.json`) |
| `tests/` | 700+ unit tests, the router evaluation and live desktop tests |

## Roadmap

- [x] Offline speech fallback
- [x] Dynamic Island with live activities
- [ ] Better offline accuracy for names
- [ ] Nepali voice commands
- [ ] Publish the clause model's training notebook
- [x] Demo video

## Contributing

Pull requests are welcome. Fork, make a branch and run:

```powershell
.venv\Scripts\python -m pytest -q tests
```

`tests\live_*.py` drive the real desktop, so run them only when the PC is idle. Keep keys and personal data out of commits. Add a model with one file in `jarvis/adapters/` and a line in `config/models.yaml`. [AGENTS.md](AGENTS.md) has more for coding agents.

## Star history

<a href="https://star-history.com/#aarsantrital-lab/JarvisDive&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=aarsantrital-lab/JarvisDive&type=Date&theme=dark">
    <img alt="Star history chart for JarvisDive" src="https://api.star-history.com/svg?repos=aarsantrital-lab/JarvisDive&type=Date">
  </picture>
</a>

## Credits

The planner loop, the elements-first screen reading and the safety review are adapted from
[Skyhop](https://github.com/techjarves/skyhop), a fork of [OpenSky](https://github.com/Abhishek764/opensky) by
Abhishek and contributors, both MIT licensed. See [NOTICE](NOTICE).

## License and credits

[MIT](LICENSE). Built on [openWakeWord](https://github.com/dscripka/openWakeWord), [Vosk](https://alphacephei.com/vosk/), [Deepgram](https://deepgram.com), [RapidOCR](https://github.com/RapidAI/RapidOCR), [Stockfish](https://stockfishchess.org) and [PySide6](https://doc.qt.io/qtforpython-6/). The settings design is inspired by PetalPilot.
