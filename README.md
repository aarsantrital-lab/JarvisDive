<div align="center">

<img src="docs/assets/banner-pixel.png" alt="JarvisDive: talk to your Windows PC. It acts while you're still speaking." width="760">

[Get started](#get-started) · [How it works](#how-it-works) · [Commands](docs/COMMANDS.md) · [Contributing](#contributing)

</div>

> [!WARNING]
> JarvisDive is early and changing fast. It is built and tested on one Windows 10 laptop, and it controls your real mouse and keyboard.

JarvisDive is a voice-first assistant for daily use and study. Say **"hey jarvis"**, then talk normally.

- **In-house clause model.** A 1.42M-parameter intent classifier, trained for this project, runs on your CPU through ONNX.
- **Local-first router.** Most commands never reach a language model.
- **Clause-by-clause execution.** "Open YouTube, search lofi and play the first one" runs one step at a time as you speak.
- **Sees the screen.** It clicks by name or position, and numbers everything when a name isn't enough.
- **A Dynamic Island.** The notch shows timers and music live, and opens into controls when you rest the pointer on it.
- **Asks first.** Sending, deleting, buying and shutting down wait for your yes.
- **Works offline too.** When Deepgram can't be reached, an on-device recognizer takes over. Download it once: `.venv\Scripts\python -m jarvis.adapters.stt_vosk`.
- **Free to run.** It uses free tiers and credits, with fallbacks when one provider is down.
- **More built in.** Timers, alarms, notes, to-dos, study tools, themes, an animated pointer, chess (against computers only) and 2048.

## Get started

You need Windows 10 or 11, Python 3.12 and a microphone.

```powershell
git clone https://github.com/aarsantrital-lab/JarvisDive
cd JarvisDive
copy .env.example .env   # add your keys, or use the setup window
.\start.cmd
```

The first run creates `.venv` and installs the requirements.

| Hotkey | Action |
|---|---|
| Ctrl+Alt+Space | Spotlight (type instead of talking) |
| Ctrl+Alt+X | Stop everything |
| Ctrl+Alt+M | Mute the mic |

```text
open notepad and spotify
click the second video
set a timer for five minutes
show numbers                  then say "seven"
quiz me on this page
```

The full list is in [docs/COMMANDS.md](docs/COMMANDS.md).

## How it works

```mermaid
flowchart LR
    A[Wake word<br>on device] --> B[Deepgram<br>speech to text]
    B --> C[Clause segmenter]
    C --> D{Rules}
    D -- match --> H[Executor]
    D -- miss --> E{Clause model<br>on device}
    E -- confident --> H
    E -- unsure or complex --> F[LLM planner<br>with fallbacks]
    F --> G[Plan validator]
    G --> H
    H --> I[Check the screen]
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

The wake word and clause model run on your laptop. After the wake word, audio goes to Deepgram. Requests the router can't handle, and questions, go to the planner with the window title and control names. Screenshots go to H Company only when something can't be found by name or you ask about the screen. Passwords, API keys and one-time codes are filtered out first.

`soul.md` (how it talks) and `memory.md` (what it knows about you) stay out of git, and are sent with questions.

## Repository

| Path | Contents |
|---|---|
| `jarvis/` | Router, pipeline, executor, screen control and UI |
| `jarvis/features/` | Voice features |
| `jarvis/adapters/` | Wake word, speech, intent, planner, vision and OCR providers |
| `jarvis/games/` | Chess and 2048 players |
| `config/` | Models, settings and speech vocabulary |
| `clause_model_v6.onnx` | The clause model (labels in `labels_v6.json`) |
| `tests/` | Unit tests, the router evaluation and live desktop tests |

## Contributing

Pull requests are welcome. Fork, make a branch and run:

```powershell
.venv\Scripts\python -m pytest -q tests
```

`tests\live_*.py` drive the real desktop, so run them only when the PC is idle. Keep keys and personal data out of commits. `.venv\Scripts\python -m jarvis doctor` checks your setup.

## License

[MIT](LICENSE). The settings design is inspired by PetalPilot.
