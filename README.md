# AI Nurse: Annual Wellness Visit chatbot

A FastAPI chatbot that walks a patient through the AWV script in `quetsion.txt` and saves a PDF summary for the care team.
The patient sees only a thank-you message; the PDF is never sent to the browser.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn main:app --reload
```

- Patient chat: http://127.0.0.1:8000
- Admin dashboard: http://127.0.0.1:8000/admin (user `admin`): counts, download one report or all as a ZIP, delete a report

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
CLINIC_NAME=Meta X Care
ADMIN_PASSWORD=choose-a-password   # required: /admin stays closed without it
REPORTS_DIR=reports                # where finished PDFs are saved
OPENROUTER_API_KEY=                # turns on the AI answer check
AI_MODEL=openai/gpt-4o-mini        # any OpenRouter model that supports structured outputs
AI_CHECKS=                         # "off" disables the check even with a key
```

## What is stored

- `data/drafts/`: half-finished visits, so entering the same name and date of birth continues from the same
  question. Removed when the PDF is saved, or after 24 hours of inactivity. **Contains health information.**
- `reports/`: one PDF per finished visit. **These contain patient health information and are not encrypted.**
- `data/stats.db`: a random visit id, dates and counts. No patient data.

Run a single server process (no `--workers`), because visits are also held in memory.

## AI answer check

When a typed answer misses part of the question (a caregiver's name without the relationship), the bot asks
once for the rest. The model (GPT-4o mini through OpenRouter) only says which part is missing; the follow-up wording is fixed in `app/ai_check.py`.
If there is no key, or the call fails, the answer is accepted as typed.

**With the check on, typed answers (including medical and drug use details) are sent to OpenRouter and on to
the model provider.** Name and date of birth are not added, though a patient may type names into an answer.
Requests ask for providers that do not collect data. That is not a Business Associate Agreement: real patient
data needs a signed one with every company that receives it.

## Added to the script

The script assumes an EHR, which is not connected, so the bot also asks: sex at birth, first or returning visit,
current opioid prescription, and (for former smokers aged 50–80) time since quitting.

## Before real patients use it

- The self-harm alert shows crisis numbers on screen and marks the saved PDF. **It does not notify staff.**
- Patients have no login. On a public address, anyone who knows a name and date of birth can open that
  half-finished visit, and anyone can submit forms. Review this and your HIPAA obligations first.
- Q3.5 scores "3–4 days" as 0, although 3–4 days of 30 minutes is under 150 minutes a week. Confirm with a clinician.

## Test

```bash
.venv/bin/python -m pytest
```
