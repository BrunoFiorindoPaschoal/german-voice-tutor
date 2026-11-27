# German Voice Tutor

A **real-time voice tutor for German** (B2 → C1) that talks with you, **remembers your previous lessons** and **corrects your mistakes on the spot**, briefly and only where it matters. It runs on free-tier APIs and local tools, so a lesson costs nothing.

> Main idea: **the LLM is the tutor's voice, not the tutor.** Memory and teaching logic live in structured state (SQLite), which is put into the prompt before each lesson and updated after it.

## What it does

- **Live voice conversation** over the Gemini Live API, with server-side voice activity detection for natural turn-taking
- **Three lesson types**
  - *Free*: open conversation
  - *Two blocks*: a grammar drill followed by conversation
  - *Mission*: a role-play of a real-life situation, then a debrief of the mistakes made during the mission
- **Memory across lessons**: the last lesson in detail, the one before in summary, the third one in a line, plus a versioned learner profile (life, plans, recurring mistakes). The tutor knows today's date and how long ago each lesson was.
- **Targeted correction**: up to 3 short corrections per turn ("Kleine Korrektur: …, what changed and why"), limited to a fixed list of error types (verb position, case/article/gender, Perfekt, prepositions, non-existent words, wrong tense, noun-verb collocations). Style and synonyms are never "corrected". No corrections during role-play.
- **Post-lesson evaluation**: transcription with Whisper (Groq or local faster-whisper) plus LanguageTool plus an LLM judge, with every reported error checked in code against what the learner actually said
- **Local web GUI**: start a lesson, follow it live, practice by text, read what the tutor remembers and review past lessons (details below)
- **Text sandbox**: the same tutor over text, in a separate database, to test prompt changes before spending a real lesson

## The GUI

`tutor gui` opens a local web app at `http://127.0.0.1:8765`. It is built with the Python standard library and inline HTML/CSS/JS: no framework, no build step, no network requests (the Inter font is embedded).

![Home: lesson stats, the three lesson types and mistakes by type](screenshots/home.png)

| Page | What it shows |
|---|---|
| **Home** | Lessons, speaking time, days since the last lesson and mistakes per lesson; one click starts any of the three lesson types (microphone and headphones are checked first); mistakes by type, one bar per reviewed lesson |
| **Lesson** | The live lesson: a voice-state orb (your turn / listening / thinking / speaking), live subtitles growing into chat bubbles, corrections highlighted, a subtitles toggle (key `L`) and the end-of-lesson summary status |
| **Practice** | A text chat with the same tutor and prompt, kept apart from the lesson memory |
| **Memory** | What the tutor will know next lesson: the learner dossier, the last three lessons at decreasing detail, and earlier dossier versions |
| **History** | Every lesson as a conversation, with the mistakes the evaluator found next to it and a button to run the review |
| **Profile** | The fields the prompt reads, editable in place |

![History: a past lesson as chat bubbles, with the mistakes panel](screenshots/history.png)

Light and dark themes (follows the system, or pin one), a layout that stacks on a phone, keyboard focus everywhere, 44 px touch targets, and a "Hide German" mode for reviewing without reading the transcript. Every panel has drawn empty, loading and error states, so a blank screen never stands in for "nothing there".

## How it works

```
 mic ─► WASAPI 48 kHz ─► resample 16 kHz ─► Pipecat pipeline ─► Gemini Live ─► speaker
                                                │
             prompt = profile + memory + today's lesson plan  (tutor/planner)
                                                │
 after the lesson:  summary + profile update (Gemini)  ─►  SQLite  (tutor/memory, tutor/state)
                    transcription + LanguageTool + LLM judge  ─►  error log (tutor/evaluator)
```

| Part | How |
|---|---|
| Language / CLI | Python 3.12, Typer (`tutor …`) |
| Real-time voice | Pipecat 1.7 + Gemini Live |
| Turn-taking | Gemini server VAD; local Silero VAD as an observer |
| Memory | One Gemini call at the end of the lesson writes a 3-level summary and a versioned learner profile |
| State | Relational SQLite, ~70 versioned SQL migrations; no RAG |
| Evaluation | Async, after the lesson: Whisper + LanguageTool + LLM |
| Models | Always configured in `.env` (primary + fallback), never hard-coded; falls back automatically when the free quota runs out |
| GUI | `http.server` + inline HTML/CSS/JS, live updates over Server-Sent Events |
| Tests | pytest, 800+ tests |
| Prompt validation | A swarm of simulated-learner agents runs 5 consecutive lessons in the sandbox and measures memory and correction quality |

**Measured results** (simulated learners): the tutor picks up where the last lesson left off in ~12/12 openings, and catches 80–95% of the target errors. The remaining weak spot is false corrections (fixing a sentence that was already right): reduced, but not zero.

## Project layout

```
tutor/
  cli/        commands: session, sandbox, gui, eval, dashboard …
  session/    live voice session (Pipecat pipeline, turn control, audio devices)
  planner/    builds the system prompt (profile + memory + lesson block)
  memory/     end-of-lesson summary and learner profile
  evaluator/  transcription, LanguageTool, LLM judge, error anchoring
  state/      SQLite access and profile
  ui/         local web GUI
migrations/   SQL schema history
tests/        pytest suite
baselines/    measurement fixtures (ASR hallucination, error events, …)
docs/         architecture decisions, spikes, phase notes
```

## Running it

Requirements: Windows (audio uses WASAPI), Python 3.12, a free [Gemini API key](https://aistudio.google.com/) and optionally a free Groq key.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e .
copy .env.example .env      # fill in GEMINI_API_KEY, model names and audio devices
tutor --help
tutor gui                   # opens http://127.0.0.1:8765
```

Tests: `pytest` (tests that call the real APIs need the keys in `.env`).

Design notes and documentation are mostly in Portuguese (my native language); the code and this overview are the place to start.

## Status

Personal project, in active use for my own German practice. Current release: [1.0.0](https://github.com/BrunoFiorindoPaschoal/german-voice-tutor/releases/tag/v1.0.0). Every architecture decision is documented in `ARCHITECTURE.md` and `docs/adr/`.
