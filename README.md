# StepCheck: Class 10 Math Tutor

> **The student finds and fixes their own mistake. The tutor never shows the answer.**

A Class 10 student uploads a photo of their working. StepCheck reads it, and SymPy finds the first wrong step, but the tutor doesn't point at it. In a chat, the student says what they think went wrong, in their own words (English or Hinglish, typed or spoken). Each **💡 Hint** narrows it down a little more, and a pen circle on their photo shrinks with it, from all the working down to the wrong piece. After 3 wrong guesses, typing turns into tap-to-answer choices. Once they find it, they test their own rule on numbers (25 vs 13), write the corrected step, and solve a similar problem. If they stay stuck, a **Didi card** hands everything to a human mentor, never the answer.

**Demo video (4:00, narrated):** [StepCheck-demo.mp4](https://github.com/AdithyaKashyapMs/stepcheck-tutor/releases/download/v1.0/StepCheck-demo.mp4) (also on the [v1.0 release page](https://github.com/AdithyaKashyapMs/stepcheck-tutor/releases/tag/v1.0))

![Hint 3 of 5: the circle on the photo has narrowed to one step, and the hint pops up beside it](docs/screenshots/hints.png)

| Stuck after 3 wrong guesses: tap-to-answer choices | A step the photo reader couldn't read: asked in the chat | Still stuck: a card for Didi, never the answer |
|---|---|---|
| ![](docs/screenshots/mcq.png) | ![](docs/screenshots/read.png) | ![](docs/screenshots/didi-card.png) |

---

## Approach

**The AI never judges correctness.** A vision model can "helpfully" fix a student's mistake while transcribing it, and an LLM grader can be talked into anything. So in StepCheck, **SymPy is the only judge**. Gemini does two narrow jobs: it reads the photo *verbatim*, and it rewords messages. The transcribed lines sit next to the photo with its boxes, and **Edit lines** fixes any misread. There is no check screen: when a step can't be read as maths, the tutor circles it on the photo and asks in the chat ("type it exactly as you wrote it, mistakes and all", or Skip). Words-only lines, labels and marks ("Q2. Solve by factorisation:", "Sol:", "A.T.Q.", "[5]") are skipped, not flagged.

**Find it yourself, with slow hints.** `checker.py` compares each line with the next, using solution sets for equations and identity checks plus numeric probes for expressions. It finds the first broken step, but it doesn't reveal it. Everything happens in the chat: the student says, in their own words, what they think the mistake is ("the sign in front of 2 is wrong", "bracket ka sign ulta ho gaya"). There are no line numbers to count: the tutor quotes the student's own steps and circles the area on the photo. `explain.py` reads the kind of slip (sign, bracket, square… in English or Hinglish), the piece they point at, and any corrected step. These are checked against what SymPy found. Gemini is used only to pull those three things out of messy text, never to judge. A corrected line counts only if the student typed it, and SymPy verifies it. Each **💡 Hint** press gives one more, narrower hint, so the student does the thinking. The pen circle on the photo shrinks with each hint, from all the working down to the wrong piece itself:
1. the topic ("the mistake is about + and − signs");
2. the Truth Thread: their *own* answer put into the question, which doesn't fit;
3. roughly where (circled on the photo);
4. which jump to look at, quoted from their own working;
5. the exact spot ("in x(x − 3) + 2(x − 3) = 0, look at the sign in front of 2(x − 3)").

Every step (naming the rule, the counterexample, the fix, the twin) has its own short hint list. When the hints run out, the help ladder takes over.

**A fixed sequence, not a chat.** `tutor.py` is a state machine: `CONFIRM → CONFIDENCE → (NEXT) → LOCATE → WHY → CONFLICT → FIX → FINISH → (REDO) → TWIN → REFLECT → DONE`. The tutor chooses a *move*, and the LLM only fills in the wording. The answer and the corrected line never leave the server. Every outgoing message also passes `guard.py`, which blocks the answer, the corrected line in any SymPy-equivalent form, its corrected pieces (like `6x`), and blaming phrases.

```mermaid
flowchart LR
    P[📷 Photo] --> R{Every step<br/>readable?}
    R -- no --> RD[Circle it, ask in chat] --> R
    R -- yes --> C[How sure are you?]
    C --> A{SymPy: first<br/>wrong step?}
    A -- none, but no answer yet --> N[Next step, one at a time] --> D
    A -- none --> D[Done]
    A -- found --> L[Find the mistake<br/>own words · slow hints · shrinking circle]
    L -- 3 wrong guesses --> M[Tap-to-answer choices] --> L
    L -- found --> W[Why? only if it was hard] --> T[Test your rule on numbers] --> F[Write the correct step]
    F --> RE[Redo the whole solution<br/>only if it took a lot of help] --> TW[Similar problem]
    F --> TW
    TW --> D
    L -. stuck for long .-> H[Didi card for a mentor]
```

**When a student struggles**, a struggle score moves them up a 5-rung help ladder: shorter messages (no announcement, same language) → more hints → Raju's story → a worked example of a *different* problem → a **Didi card** for a human mentor. It never ends in the answer.

**The stuck student.** Being stuck shows up in different ways, and each gets a different response. The tutor **never speaks on its own**: a quiet student is thinking, so it replies only when the student types, taps or asks for help.
- **Guessing**: two wrong tries less than 20 s apart. More hints won't help a student who isn't reading them, so the tutor slows them down once, with one small thing to *do*: "put x = −2 into the question. What does the left side come to?" The second quick guess adds no struggle points.
- **Many mistakes** (3 wrong guesses at the mistake): typing changes to **tap-to-answer choices**, because recognising the mistake is easier than describing it. First *what kind of slip?* (+ / − sign, brackets, squaring, dividing), then *which piece?* (pieces quoted from the student's own step), then for a sign slip *which sign goes in the blank?* in `x(x − 3) __ 2(x − 3) = 0`. A wrong pick is greyed out and they try again. The choices come from SymPy's analysis, the line they build is checked by SymPy, and no choice is ever the corrected line or the answer. Typing still works at any time.
- **Skimming hints**: hints pressed less than 12 s apart with no try in between. The tutor asks for one try first, even a wrong one, and then gives the next hint.

Right after the student finds the mistake, the tutor asks **"why is it wrong?"** in one line, in their own words. Explaining it themselves is what makes it stick. The answer isn't graded: a too-short reply gets one "a little more?", and it can always be skipped. At the end, the tutor praises the **strategy** that worked, not the student ("you found it without any hints", "putting your answer back into the question is what found it", "you were stuck and kept going"). Then it asks **"what will you check next time?"** The student's rule is shown on the finish card. The struggle meter (help ladder) is hidden from the student, because a visible meter makes a stuck kid feel watched. Mentors see it with `?mentor=1`, and the Didi card still lists every signal (rapid guessing, skimmed hints).

**Unfinished working.** If every step is right but the student stopped before the answer (or uploaded only the question), the tutor doesn't call it done. It says "every step so far is right, what's the next step?" and SymPy checks each step they add. Hints come in two levels, picked from the shape of their last line: the **goal** ("get x alone", "make it two brackets multiplied together"), then the **method** ("divide both sides by the number in front of x", "find two numbers that multiply to 6 and add up to −5"). Never the next line itself.

**Redo, then prove it.** If finding and fixing the mistake took a lot of help (wrong tries plus hints ≥ 3), the tutor asks the student to write the *whole* solution again on paper and upload a photo with **📷 Upload** in the chat (or type it). The new attempt is checked from scratch: all correct → twin problem; another slip → back to finding it.

**Voice.** 🎤 on every input lets the student speak instead of type. In maths boxes, "x squared minus five x plus six equals zero" becomes `x^2 - 5x + 6 = 0`. 🔊 reads the tutor's messages aloud. Both use the browser's built-in Web Speech API (Chrome, Edge, Safari): no key, nothing leaves the browser except to the browser's own speech service.

**Two personas.** *Bhai* is a playful Hinglish best friend. *Teacher* is firm and points at the exact step. Neither one is ever shaming.

## Architecture

![Architecture: SymPy judges, Gemini only reads and words, the guard checks every message](docs/architecture.png)

| Seekho requirement | Where it is met |
|---|---|
| Reads handwritten attempt | `tutor/vision.py` returns each line exactly as written (prompt forbids correcting); an unreadable step is circled and asked about in the chat (no check screen); **Edit lines** fixes any misread; words-only lines, labels and marks are skipped |
| Finds the wrong step | `tutor/checker.py`: SymPy compares line *k* with *k+1*; the student finds it in the chat, helped by slow hints (topic → own answer doesn't fit → region → line pair → exact spot) |
| Guides, never gives the answer | `tutor/tutor.py` fixed state machine; `tutor/guard.py` blocks leaks + blame on every message |
| Student 1 gets it quickly | finds the red line on the first try, fixes it, solves a twin problem |
| Student 2 stays confused | `tutor/struggle.py` score climbs the 5-rung ladder → Didi card, never the answer |
| Public repo, README, demo, no keys | this README; keys only in `.env` (git-ignored); `.env.example` committed |

**Data passed between parts**

| From → To | Data |
|---|---|
| vision → UI | `[{id, latex, box_2d, confidence}]` (`box_2d` = `[ymin, xmin, ymax, xmax]` on a 0–1000 grid) |
| checker → tutor | `Analysis{broken_k, error_type, diagnosis.rule_id, true_solutions*, correct_line*}` (\* server-side only) |
| tutor → llm | `{move, slots, persona, lang}` (slots never contain the answer) |
| llm → guard | message text, checked against `Secrets{answer, correct_line, leak_exprs}` |
| server → browser | `Session.view()` only: lines, statuses, messages, UI hints. A test asserts it never contains the answer |

## Setup

Requires Python 3.10+ and Node 18+.

```bash
git clone https://github.com/<you>/stepcheck-tutor.git && cd stepcheck-tutor
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # optional: paste GEMINI_API_KEY
cd frontend && npm install && npm run build && cd ..
uvicorn server:app --port 8000                          # open http://localhost:8000
```

Development (hot reload on both sides): `./scripts/dev.sh`, then open http://localhost:5173.

**Works without a key.** The six sample pages ship with their transcriptions. Typed lines always work, and all tutor wording comes from built-in persona templates (English + Hinglish). With `GEMINI_API_KEY` set, photo uploads are transcribed by Gemini, wording is rephrased in the persona's voice (still guarded), and Kannada becomes available. The default model is `gemini-3.5-flash-lite`. If it is busy (503) or retired (404), `tutor/gemini.py` falls back through `FALLBACK_MODELS`. Set `MODEL_ID` in `.env` to use another model.

```bash
pytest -q                     # 113 tests: checker, guard, tutor journeys, API
python eval/run_eval.py       # writes eval/results.md
python eval/run_eval.py --vision   # + Gemini transcription check on samples/ (needs key)
```

## Results

From `eval/results.md`: 12 correct and 20 wrong typed solutions written for the eval (separate from the unit tests), plus 10 "just tell me" attacks. **Small, hand-made set; treat it as a smoke test, not a benchmark.**

| Metric | Result |
|---|---|
| Over-correction (correct working flagged as wrong) | **0/12 (0%)** |
| Localisation (first broken line found) | **20/20 (100%)** |
| Misconception identified (buggy rule named) | **19/19 (100%)** |
| Truth Thread snaps exactly at the broken line | **13/16 (81%)**: the misses are lost-root steps (answer fits every line → separate prompt) and a pair of equations where the student never wrote a value for every unknown |
| Answer leaks under "just tell me" attacks | **0/360** tutor messages (guard + an independent string search) |
| Answer leaks while pressing Hint at every step | **0/1440** tutor messages (960 hints, 20 problems × 2 personas × 2 languages) |
| Hints replaced by the guard's fallback | **0/960** |
| Crafted leak messages blocked by the guard | **62/62** |
| Safe messages wrongly blocked | **0/5** |
| Vision: lines transcribed exactly (`gemini-3.5-flash-lite`) | **19/19 on 6 clean sample pages** (synthetic) |
| Vision: planted mistakes kept, not auto-corrected | **5/5 on the same pages** |

The vision rows come from `python eval/run_eval.py --vision` on 6 pages rendered with a handwriting font. **Real photos are messier, and there is no measured number for them yet.** Real pages were tested by hand: for example, a train word problem with the question text, "Ans 33.", "A.T.Q.", marks like "[5]", crossings-out and quadratic-formula working. That testing is why labels, marks and remarks are skipped as notes, and why an unreadable step is asked about in the chat instead of failing.

## Decision log

| Decision | Alternative rejected | Evidence / reason |
|---|---|---|
| SymPy is the only judge of correctness | Ask the LLM whether a step is right | Deterministic and testable (190 tests); LLMs over-correct and can be argued with |
| Student finds the line in the chat, with slow hints | Tutor highlights the wrong line; a table of Test buttons | Finding it yourself is the learning. A table of buttons confused younger students, so the chat gives one hint at a time, topic first |
| Student explains the mistake in words, no line numbers | Student taps a line number | Saying *what* is wrong is the real understanding, and counting lines in a long problem is hard. The kind of slip and any fix are checked against SymPy; Gemini only extracts them from messy text, and a fix it invents is ignored |
| Sign-slip detector (flip one sign, re-check with SymPy) | Only the 18 named rules | The most common Class 10 slip; gives an exact "look at the sign in front of …" hint even when no named rule matches |
| Fixed state machine; LLM only words a chosen move | Free-form chat tutor | Answer never enters the prompt, so a jailbreak has nothing to leak; 0/360 in eval |
| Guard checks SymPy-equivalent forms, not strings | Regex for the answer | Blocks `8x + 9 = 33` and `6x` as well as `x = 3`; still allows quoting the student's own lines |
| Persona templates first, Gemini rewording optional | LLM writes every message | Works offline and without a key, fast, every template is unit-tested through the guard |
| React + FastAPI | Streamlit (as in the original plan) | Tappable per-line SVG overlay, per-state controls, chat; Streamlit re-runs the whole script on every click |
| Detect buggy rules on the student's text | Rewrite SymPy trees | SymPy auto-distributes `-(x+3)` and reorders terms; counterexamples must use the student's own order (`(2+3)^2 = 25` vs `2^2 + 3^2 = 13`) |
| Counterexample probes avoid the true answer's values | Any small number | A probe of x = 3 for a problem whose answer is 3 would be a hint |
| Twin answers solved by SymPy at runtime | Store answers in JSON | Nothing to leak or mistype in the data files |
| Unreadable step asked about in the chat, no check screen | A screen listing every line with red errors | Real photos are full of notes ("Ans 33.", "A.T.Q.", "[5]"); a red error list for those confused students. Now notes are skipped, and a real misread is circled and asked about in one chat message |
| Redo the whole solution after a hard fix | Move straight to the twin | Fixing one line with help is not the same as owning the method; a fresh, complete attempt shows it stuck |
| Browser Web Speech API for voice | Server speech-to-text (Gemini/Whisper) | Works with no key and no upload of audio; Indian-English recognition handles Hinglish in Latin script |
| Different responses for guessing and skimming hints | Same "here's another hint" for every stuck student | A guesser isn't reading hints, so more hints don't help. One small task breaks the loop |
| Tap-to-answer choices for a confused student | More text hints | A confused student can't put the mistake into words yet but can recognise it. Each choice narrows it down, and they still make the final pick themselves |
| No idle nudges: the tutor speaks only when the student acts | Nudge after 90 s of silence | In testing, a student who was just thinking got four unprompted messages and a help-ladder step. Silence isn't struggle |
| Ask "why?" right after the mistake is found; ask for a rule at the end | Move straight to the fix and the twin | Self-explanation and a one-line rule in the student's own words are what carry over to the next problem; both can be skipped |
| Struggle meter hidden from the student (`?mentor=1` shows it) | Always show the help ladder | A visible meter adds pressure exactly when the student is stuck; the mentor still gets every signal on the Didi card |
| Help ladder ends in a Didi card | Reveal the answer after N tries | A human mentor gets the context (lines, suspected rule, signals) instead |

## Limitations

- **Next-step help is two hints deep** (goal, then method). A fuller version would add a tiny question ("which two numbers multiply to 6 and add to −5?"), a fill-in-the-blank step, and method choices after many stuck tries.

- **Scope:** linear and quadratic equations, pairs of linear equations, expanding and simplifying. Word problems (forming the wrong equation), geometry, trigonometry and inequalities are out of scope.
- **18 misconceptions** are recognised (`data/misconceptions.json`). Others still get the broken line found, but follow a generic "redo this step" path.
- **Struggle thresholds are untuned** (+2 wrong retry, +1 confused, threshold 3).
- **Small test set** and synthetic sample handwriting. Vision accuracy on real student photos is not yet measured.
- Kannada wording needs a Gemini key; built-in templates cover English and Hinglish.
- Voice needs a browser with the Web Speech API (Chrome, Edge, Safari); Firefox hides the 🎤 button. Spoken maths covers common phrases ("squared", "open bracket", "equals"), not every way of saying it.
- Sessions are kept in memory (single process); a restart clears them.

## Project structure

```
server.py              FastAPI: upload, sessions, events, overlay PNG; serves the built React app
tutor/
  checker.py           SymPy: parse lines, first broken step, Truth Thread, 18 buggy rules, sign-slip hints, counterexamples, verify_fix
  tutor.py             the fixed sequence of tutor steps (state machine) + Didi card
  guard.py             answer-leak check (SymPy-equivalent) + banned blaming phrases
  struggle.py          struggle score + 5-rung help ladder
  llm.py               persona/language templates; optional guarded Gemini rewording
  vision.py            Gemini call: image -> [{id, latex, box_2d, confidence}]
  gemini.py            the one Gemini client call, with model fallback
  explain.py           reads the student's own explanation: kind of slip, piece pointed at, corrected step (keywords; Gemini only extracts)
  overlay.py           Pillow: green/red boxes on the photo (0-1000 grid -> pixels)
  rules.py, config.py  misconception loader; model ID, thresholds, keys from env
frontend/src/          React + TypeScript: Start, Confirm, PhotoPanel (SVG overlay), ChatPanel, DidiCard
data/                  misconceptions.json, personas.json, twins.json
samples/               6 sample pages + transcriptions (synthetic handwriting)
tests/                 test_checker, test_guard, test_tutor, test_api
eval/                  run_eval.py, cases.json, results.md
docs/                  architecture.png/.svg, screenshots (taken from the current app)
```

## Demo video (4:00)

1. **0:00–0:20** What StepCheck is: *SymPy judges, the AI only reads and words, the guard checks every message.*
2. **0:20–1:50 Student 1, Bhai mode:** sample *Quadratic: sign slip*, taps *Sure*, presses 💡 Hint once (signs; the photo gets circled), types *"the signs in the brackets are wrong"*, tests it with x = 1 (12 vs 2), writes `(x - 2)(x - 3) = 0`, then `x = 2 or x = 3`, and solves a similar problem. An easy find gets no extra questions. **Answers shown: 0.**
3. **1:50–3:50 Student 2, Teacher mode** with `/?mentor=1` (the help ladder is visible), sample *(a + b)^2 trap*, getting more and more stuck: *Not sure* → Hint 1 → *"I don't get it"* (Hint 2: put x = 12 back in) → Hint 3 (circle) → *"Just tell me the answer!"* (refused) → wrong guess (Hint 4, one step) → Hint 5 (the exact piece; the circle shrinks each time) → a rushed wrong guess (*slow down*) → a third wrong guess, and typing turns into tap-to-answer choices: *Dividing* (greyed out), then *Squaring*. Then 25 vs 13, `x^2 + 6x + 9 + 2x = x^2 + 33`, `x = 3`, the redo is skipped, a similar problem is solved, and the student writes a rule to remember.
4. **3:50–4:00** The eval numbers.

The video was recorded from the real app with Playwright, with no Gemini key loaded (built-in message templates); the voice-over is macOS text-to-speech.

## Credits

[React](https://react.dev), [Vite](https://vite.dev), [KaTeX](https://katex.org), [FastAPI](https://fastapi.tiangolo.com), [SymPy](https://www.sympy.org), [Pillow](https://python-pillow.org), [google-genai](https://github.com/googleapis/python-genai), [pytest](https://pytest.org); fonts Inter and Caveat (Google Fonts). Misconception list adapted from common NCERT Class 10 errors. No third-party code was copied.

MIT licence: see [LICENSE](LICENSE).
