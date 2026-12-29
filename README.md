# AI CRM Copilot

Sales enquiries arrive as free text. Someone has to read each one, judge how
serious it is and copy that into the CRM. This project drafts that work with an
LLM, **asks a person to approve it**, and only then updates HubSpot.

All contacts and companies used here are fictional.

## How it works

```mermaid
flowchart TD
    A[Enquiry] --> B[n8n webhook]
    B --> C["POST /webhook/contact: validate and check duplicates"]
    C -->|duplicate| D[Reply: duplicate]
    C -->|new| E["POST /review: find the existing HubSpot contact"]
    E --> F[LLM returns fixed JSON]
    F --> G{Review in Telegram}
    G -->|Edit| H["Reviewer sends an /edit command"]
    H -->|updated review, still pending| G
    G -->|Reject| I[No CRM change]
    G -->|Approve| J[Update five ai_ contact properties]
```

n8n receives the enquiry and calls the Python API. The LLM, approval and HubSpot
logic all live in Python. When an email is supplied, `/review` first looks up the
existing HubSpot contact, and stops before calling the LLM if there is no match.
Without an email, the review proceeds without a HubSpot link.

**Edit** lets the reviewer change `priority`, `intent`, `action` or `summary` with
a command such as `/edit 4 priority high`. The value is validated, the original
analysis is kept, and the review is sent again for a decision.

**Stack:** Python, FastAPI, Pydantic, SQLite, Groq (`openai/gpt-oss-20b`),
Telegram Bot API, HubSpot API, n8n Community Edition in Docker, pytest.

## Safety choices

- The app writes to HubSpot only after a person approves the review.
- It can write five contact properties only, all starting with `ai_`.
- It never creates or deletes contacts.
- Every API endpoint except `/health` needs an API key.
- A completed sync is not repeated. A failed sync can be retried.
- If HubSpot already holds the same values, nothing is written.
- Missing budget, timeline or requirements are reported as `unknown`.
- The LLM is sent the message and company, not the name or email fields. Anything
  personal typed inside the message is still sent.
- The app's logs hold step names, IDs and result codes, not names, emails or
  messages.

The message is also shown in Telegram, the analysis is stored in SQLite, and n8n
may keep the data of failed runs. Use fictional data.

## Evaluation

Results on 100 synthetic enquiries, before and after revising the prompt:

| Metric | First prompt | Revised prompt |
|---|---:|---:|
| Intent accuracy | 96/100 | 92/100 |
| Priority accuracy | 83/100 | 96/100 |
| Budget handling | 100/100 | 100/100 |
| Timeline handling | 100/100 | 100/100 |

Priority improved, but intent got worse.

Budget and timeline handling means `unknown` was used when the fact was not
stated, and not used when it was. It does not show that amounts or dates were
extracted correctly.

The first run exposed a prompt injection weakness: in row 98 the message asked for
high priority and the model gave it. The revised prompt treats customer text as
untrusted data and tells the model not to obey priority requests inside it. Row 98
was rated low in the second run. This is one test case, so it does not show the
weakness is solved. Human approval remains the key safeguard before any HubSpot
update.

The messages are synthetic, the labels were created with AI assistance, and the
same examples are used to refine the prompt. These results do not establish
real-world accuracy.

[Evaluation details](docs/evaluation.md)

## Screenshots

**Human approval in Telegram**

![Telegram approval](docs/images/1-telegram-approval.png)

**HubSpot after approval**

![HubSpot updated](docs/images/2-hubspot-updated.png)

**A second sync is skipped**

![Loop protection](docs/images/3-loop-protection.png)

**Duplicate enquiry**

![Duplicate check](docs/images/4-duplicate-check.png)

**n8n workflow**

![n8n workflow](docs/images/5-n8n-workflow.png)


## Setup (Windows PowerShell)

You need Python (developed on 3.13), Docker Desktop, a Telegram bot and a HubSpot
account. Groq is optional because mock mode works without a key.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `.env`. Never commit it.

| Setting | Meaning |
|---|---|
| `API_KEY` | Required. A long random value that callers send as `X-API-Key` |
| `LLM_MODE` | `mock` (keyword matching, not AI) or `groq` |
| `GROQ_API_KEY` | Needed for `groq` |
| `TELEGRAM_BOT_TOKEN` | From @BotFather |
| `TELEGRAM_CHAT_ID` | Run the bot with this empty, message it, and it prints your ID |
| `HUBSPOT_SERVICE_KEY` | Service key with contact read and write |

To create an `API_KEY` on your clipboard without printing it:

```powershell
$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
-join ($bytes | ForEach-Object { $_.ToString("x2") }) | Set-Clipboard
```

In HubSpot, create these contact properties: `ai_intent`, `ai_priority`,
`ai_summary`, `ai_next_action`, `ai_review_id`. The contact must already exist.

### Run

Use two terminals:

```powershell
python -m uvicorn app.main:app --reload   # API on 127.0.0.1:8000
python -m app.telegram                    # bot, run only one copy
```

Run both from the project folder with the virtual environment active.

n8n reaches the API at `http://host.docker.internal:8000`, because `localhost`
inside a container means the container itself. With Docker Desktop on Windows this
works with the default command above. If your Docker setup cannot connect, adding
`--host 0.0.0.0` helps, but it also exposes the API to your network. The API key
travels over plain HTTP, so do this only on a network you trust.

## n8n

**Fresh setup only.** If an `n8n` container already exists, use `docker start n8n`.

n8n encrypts saved credentials with a key. Keep it in a file outside this project.
This creates one only if the file does not exist, without printing the key:

```powershell
$file = "$env:USERPROFILE\.n8n-secrets\n8n.env"
if (-not (Test-Path $file)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $key = -join ($bytes | ForEach-Object { $_.ToString("x2") })
    Set-Content -Path $file -Value "N8N_ENCRYPTION_KEY=$key" -Encoding ascii
    Remove-Variable key, bytes
}
```

```powershell
docker volume create n8n_data

docker run -d --name n8n --restart unless-stopped `
  -p 127.0.0.1:5678:5678 `
  --env-file "$env:USERPROFILE\.n8n-secrets\n8n.env" `
  -e GENERIC_TIMEZONE="Asia/Kolkata" -e TZ="Asia/Kolkata" `
  -e N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true `
  -v n8n_data:/home/node/.n8n `
  docker.n8n.io/n8nio/n8n
```

- Generate your own key for a new installation.
- An existing `n8n_data` volume needs its original key. Do not generate a new one.
- Back the key up in a password manager. Never share or commit it.

Open http://localhost:5678 and import `n8n/workflow.json`. Create a **Header Auth**
credential with name `X-API-Key` and your `API_KEY` as the value, and select it in
both **Save enquiry** and **Send for approval**. Then click **Execute** and send
one test enquiry:

```powershell
$body = @{
  name    = "Priya Sharma"
  email   = "priya.sharma@example.com"
  company = "ABC Technologies"
  message = "We would like a chatbot demo next week. Our budget is around 2 lakh."
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "http://localhost:5678/webhook-test/contact-enquiry" -ContentType "application/json" -Body $body
```

The test URL accepts one request per click. The reply is `sent_for_approval` with
a `review_id`, or `duplicate` with a `record_id` if this enquiry was sent before.

## API

All endpoints except `GET /health` need the header `X-API-Key`. A missing or wrong
key returns 401. On the docs page, use **Authorize**.

| Endpoint | Body | Purpose |
|---|---|---|
| `GET /health` | none | Is the API running? |
| `POST /webhook/contact` | `name`, `email`, `message`, `company` (optional) | Validate and de-duplicate |
| `POST /analyze` | `message`, `company` (optional) | LLM analysis only, saves nothing |
| `POST /review` | `message`, `company` and `email` (both optional) | Analyse and send to Telegram |
| `GET /reviews/{id}` | none | Review and HubSpot status |
| `POST /reviews/{id}/sync` | none | Retry a failed HubSpot update |

Without an `email`, a review is not linked to HubSpot.

Interactive docs: http://127.0.0.1:8000/docs

## Tests, logs and evaluation

```powershell
python -m pytest                        # no real Telegram, HubSpot or LLM calls
python -m app.logs                      # recent execution log
python -m evals.run_eval --mode mock    # free check of the script, not AI
python -m evals.run_eval --mode groq    # real model, slow on the free plan
```

The evaluation skips rows already in `evals/results_<mode>.csv`, so it can resume
after a rate limit. Rename or delete that file to start a fresh run.

## Project layout

```
app/        API, validation, storage, LLM, approval, Telegram, HubSpot, logs
n8n/        Workflow export
evals/      Dataset, script and results
docs/       Evaluation notes and screenshots
tests/      Automated tests
```

## Known limitations

- The API uses one shared key, with no user accounts.
- The n8n webhook has no authentication. Keep it on your own machine.
- If `/review` fails after an enquiry is saved, resending it returns `duplicate`.
- Calling `/review` twice creates two reviews.
- A review can stay `syncing` if the program stops during a HubSpot update.
- Duplicate check matches the same email and message only, ignoring case and spaces.
- Prompt changes cannot guarantee protection against prompt injection.