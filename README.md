# AI Nurse: Annual Wellness Visit chatbot

A FastAPI chatbot that walks a patient through the AWV script in `quetsion.txt` and saves a summary for the care team, as a PDF
and as plain text to paste into the EMR. The patient sees only a thank-you message; neither file is sent to their browser.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn main:app --reload
```

- Patient chat: http://127.0.0.1:8000
- Admin dashboard: http://127.0.0.1:8000/admin (user `admin`): counts, copy a report's text, download one report or all as a ZIP, delete a report

## Tests

```bash
.venv/bin/python -m pytest            # API and PDF tests, plus the browser tests when Chromium is available
.venv/bin/playwright install chromium # once, for the browser tests in tests/test_ui.py
```

`tests/test_ui.py` starts the app and walks the whole interview at phone, tablet and desktop sizes. To use a Chromium
you already have, set `PLAYWRIGHT_CHROMIUM_PATH` to its executable.

## Deploy to nurse.metacare.one

The server already runs Caddy in a container (`remiai-caddy-1`) on ports 80 and 443. This app joins that
Caddy's Docker network and publishes no ports of its own.

1. Add a DNS **A record** for `nurse.metacare.one` pointing to the server's public IP.
2. Copy the project to `/opt/Nurse-AI`. Leave out `.env`, `data/`, `reports/` and `.venv/`.
3. Start the app:

```bash
cd /opt/Nurse-AI
cp .env.example .env
nano .env                      # set ADMIN_PASSWORD, PROXY_NETWORK and OPENROUTER_API_KEY
docker compose up -d --build
docker compose ps              # should show "healthy" after a few seconds
```

4. Back up the existing Caddyfile, then add the block in `nurse.caddy` to the end of it. To find the file:

```bash
docker inspect remiai-caddy-1 --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}'
```

5. Check the file, then reload. Reload only if the check passes:

```bash
docker exec remiai-caddy-1 caddy validate --config /etc/caddy/Caddyfile
docker exec remiai-caddy-1 caddy reload --config /etc/caddy/Caddyfile
```

6. Open https://nurse.metacare.one and https://nurse.metacare.one/admin (user `admin`).

To update: copy the new files, then `docker compose up -d --build`.

To back up the finished PDFs:

```bash
docker compose cp app:/app/reports ./reports-backup
```

Reports and half-finished visits live in Docker volumes. `docker compose down` keeps them;
**`docker compose down -v` deletes them.**

If the AI check is on but never asks a follow-up, look for errors with
`docker compose logs app | grep "AI answer check"`.

## Settings (`.env`)

```
ADMIN_PASSWORD=choose-a-password   # required: /admin stays closed without it
PRACTICES=                         # a login for each practice, see above
REPORTS_DIR=reports                # where finished PDFs are saved, one folder for each practice
OPENROUTER_API_KEY=                # turns on the AI answer check
AI_MODEL=openai/gpt-4o-mini        # any OpenRouter model that supports structured outputs
AI_CHECKS=                         # "off" disables the check even with a key
```

## A login for each practice

Add each practice to `.env`, then restart (`docker compose up -d`):

```
PRACTICES=sunrise:a-long-password,oak-clinic:another-long-password
```

- **Patients** start at `https://nurse.metacare.one/?practice=sunrise`. Put that link on the practice's tablet.
- **Front desk staff** sign in at `/admin` with the user `sunrise` and its password. They see, copy and delete
  only the reports of patients who started from their own link.
- `admin` still sees every report, including those of patients who used the plain address.

Names are letters, digits and hyphens. Passwords need 8 characters or more, without commas.

## Spanish

The same app speaks Puerto Rican Spanish at `https://nurse.metacare.one/es`, or `/es?practice=sunrise` for a
practice. There is no language button: open the address for the patient's language.

- **Report:** in English. Answer choices are stored in English; typed or spoken written answers stay as the
  patient gave them.
- **Her voice and lips** are recorded ahead (`app/static/mia/es/`), made with `mia-studio` from a Chatterbox
  voice copied from [OpenSLR 74](https://www.openslr.org/74/) (CC BY-SA 4.0: credit it, and have the licence
  checked before patients hear it). The server has no Spanish voice, so names and written answers are shown on
  screen while she asks "¿Es correcto?".
- **Listening** uses a second, multilingual Whisper model (`small`, set by the `WHISPER_ES_MODEL` build argument).
  It is slower and uses more memory than the English one: watch both on your server.
- **Wording** is in `app/spanish.py` (questions), `app/static/i18n.js` (screens) and `app/voice_es.py` (how replies
  are understood). It is a draft. **Before real patients,** a Puerto Rican Spanish speaker should check it, and the
  health questionnaires (PHQ, AUDIT-C) should use their official Spanish versions. A changed spoken line needs a
  new recording and clip.

## On a tablet

The app fills the whole screen of a tablet, upright or on its side.

- **iPad:** open the practice's link in Safari, tap **Share**, then **Add to Home Screen**. Open it from that icon
  and Safari's bars are gone.
- **Android:** the browser's bars hide when the patient taps **Start**. **Add to Home screen** also works.

## What is stored

- `data/drafts/`: half-finished visits, so entering the same name and date of birth continues from the same
  question. Removed when the PDF is saved, or after 24 hours of inactivity. **Contains health information.**
- `reports/`: one PDF and one text file per finished visit. **These contain patient health information and are not encrypted.**
- `data/stats.db`: a random visit id, the practice, dates and counts. No patient data.

Run a single server process (no `--workers`), because visits are also held in memory.

## Two ways to answer

The visit opens on a **Start** button under Mia. The page asks for the microphone once, Mia asks for the
patient's name and date of birth aloud (they can be spoken or typed, and are confirmed on screen), and then the
interview runs hands-free: Mia asks each question, listens, and moves on. Tapping a text box stops her
listening, so the patient can type or correct an answer. When a spoken reply isn't clear she asks "Did you say ...?"
and records it only after a yes.
The patient can answer while she is still talking, or tap an answer. **Chat** at the top switches to a quiet text
chat with the whole conversation (the microphone is off there), and **Video** switches back; no answers are lost.
If the microphone is refused, the chat opens instead. If the patient asks Mia a question, she says
"Please ask a staff member."

Spoken replies are matched to options by fixed rules in `app/voice.py`; if a reply isn't clear, Mia asks again.

Both speech models run on this server, so no audio goes to another company and recordings are not saved:

- **Kokoro** speaks (voice `af_heart`; change with `KOKORO_VOICE`).
- **Whisper** (`base.en`, through faster-whisper) understands the patient.

The Docker build downloads them, with the Spanish listener (about 1 GB). The app needs up to 2 GB of memory and works best with at least
2 CPU cores. After the first start it spends several minutes preparing the script's speech in the
background; until then some questions take a few seconds to play. The interview needs HTTPS.

## The nurse on screen

A real-looking nurse, who is not a real person. She sits and blinks while she listens, and plays a ready-made video
clip of each line she says. It costs nothing per visit, and nothing is sent anywhere. The screen does not say
that she is virtual. She is left out on short screens and while the phone keyboard is open.

- `app/static/mia/idle.mp4`: her sitting quietly. `poster.jpg` is shown while it loads.
- `app/static/mia/clips/`: one silent clip per line, and `index.json` saying which is which. **These are not made
  by the server.** Without them she is still heard, but her lips do not move.
- The clips were made with a separate tool, `mia-studio`, on a computer with a graphics card. It is not part of this
  project, so keep your copy of it.
- **If you change a question or anything Mia says**, the new line needs a clip; until then she is heard, but her lips
  do not move. Put the new list of lines in the tool's `lines.txt`, run it, and copy its `output/clips/` here:
  `python -c "from app.speech import script_sentences as s; print('\n'.join(s()))" > lines.txt`
- Her portrait and video were generated with Google's AI tools. Check that their terms allow your use before
  going live.

## AI answer check

When a typed answer misses part of the question (a family member without the condition they had), the bot asks
once for the rest. The model (GPT-4o mini through OpenRouter) only says which part is missing; the follow-up wording is fixed in `app/ai_check.py`.
If there is no key, or the call fails, the answer is accepted as typed.

In the voice interview, the model is also asked what a spoken reply to a choice question means when the fixed
rules in `app/voice.py` can't tell. If it is sure, the answer is saved; if not, Mia asks "Did you say …?" and waits
for "yes". On the self-harm question she always asks. If there is no key, or the call fails, she asks again.

**With the check on, typed answers, and spoken answers the rules can't read (including medical, sexual health,
drug use and self-harm details), are sent to OpenRouter and on to the model provider.** Name and date of birth are not added, though a patient may type names into an answer.
Requests ask for providers that do not collect data. That is not a Business Associate Agreement: real patient
data needs a signed one with every company that receives it.

## Added to the script

The script assumes an EHR, which is not connected, so the bot also asks: sex at birth, first or returning visit,
current opioid prescription, and (for former smokers aged 50–80) time since quitting.

Left out of the script at the clinic's request: Q1.1 (language, hearing and visual assistance) and its caregiver
follow-ups.

## Before real patients use it

- The self-harm alert shows crisis numbers on screen and marks the saved PDF. **It does not notify staff.**
- Patients have no login. On a public address, anyone who knows a name and date of birth can open that
  half-finished visit, and anyone can submit forms. Review this and your HIPAA obligations first.
- Q3.5 scores "3–4 days" as 0, although 3–4 days of 30 minutes is under 150 minutes a week. Confirm with a clinician.

## Test

```bash
.venv/bin/python -m pytest
```
