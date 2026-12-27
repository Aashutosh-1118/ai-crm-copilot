# AI CRM Copilot

## 1. What it does
When finished, it will take a new enquiry, have an LLM summarise and classify it
(missing facts marked "unknown"), ask a human to Approve, Edit or Reject on
Telegram or Slack, and only then update HubSpot.

**Today (Phase 2)** it receives, validates and de-duplicates enquiries, and analyses a
message into fixed JSON.

## 2. Architecture
    Fictional enquiry
          |
    FastAPI webhook ----> validation ----> duplicate check (SQLite)   [built]
          |
    LLM, fixed JSON output (POST /analyze)                            [built]
          |
    Human approval: Telegram or Slack                                 [Phase 3]
          |
    HubSpot update with loop protection                               [Phase 4]
          |
    Logs, 100-contact evaluation                                      [Phase 5]

n8n will connect these steps. `n8n/workflow.json` is a placeholder for now.

## 3. Folder structure
    app/main.py       API endpoints and error handling
    app/schemas.py    Input and output models
    app/rules.py      Duplicate-matching rules
    app/db.py         SQLite storage
    app/llm.py        Mock and Groq analysis
    app/hubspot.py    Placeholder
    app/__init__.py   Marks app as a Python package
    n8n/              Workflow export (placeholder)
    evals/            Sample CSV and evaluation placeholder
    tests/            Automated tests

## 4. Prerequisites
- Python 3.10 or newer
- VS Code with the Python extension
- Postman

## 5. Install (Windows PowerShell)
Open the `ai-crm-copilot` folder in VS Code (File > Open Folder), then
Terminal > New Terminal:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env

These commands call the virtual environment's Python directly, so you do not
need to activate it or change the PowerShell execution policy.

## 6. Run the server
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload

Open http://127.0.0.1:8000/health or http://127.0.0.1:8000/docs.
Press Ctrl+C to stop.

## 7. Test with Postman
**Health:** GET `http://127.0.0.1:8000/health` returns `200` and `{"status":"ok"}`.

**Webhook:** POST `http://127.0.0.1:8000/webhook/contact`.
Choose Body > raw > JSON:

    {
      "name": "Asha Verma",
      "email": "asha@example.com",
      "company": "Demo Labs",
      "message": "Can we see a demo of your support chatbot?"
    }

| Try | Expected |
|---|---|
| Send once | 201, `accepted` |
| Send again | 200, `duplicate` |
| Change only the message | 201, `accepted`, `known_contact: true` |
| Change email to `abc` | 422, `invalid_input` |

To start fresh, stop the server and delete `crm_copilot.db`.

**Analyze:** POST `http://127.0.0.1:8000/analyze`

    {
      "company": "Demo Labs",
      "message": "Can we see a demo of your support chatbot?"
    }

Returns `200` with the fixed JSON. `source` is `mock` or `groq`.
To use Groq, set `LLM_MODE=groq` and `GROQ_API_KEY` in `.env`, then restart the server.
In Groq mode the message and company are sent to Groq, so use fictional data only.

## 8. Run tests
    .\.venv\Scripts\python.exe -m pytest

## 9. Implemented
- Health and webhook endpoints
- Input validation with length limits
- Duplicate check: same email and same message (ignoring case and extra spaces)
- Logging without names, emails or messages
- LLM analysis with mock mode and Groq strict JSON output
- Tests

## 10. Not implemented yet
- Phase 3: Telegram or Slack approval
- Phase 4: HubSpot updates and loop protection
- Phase 5: execution logs, 100-contact evaluation
- Phase 6: documentation and demo video

**Security:** the webhook has no authentication yet. Keep it on your own machine
(the default) and do not expose it to the internet. Use fictional data only.


## Demo

### Human approval on Telegram
![Telegram approval](docs/images/1-telegram-approval.png)

### HubSpot updated after approval
![HubSpot fields](docs/images/2-hubspot-updated.png)

### Loop protection
![Second sync skipped](docs/images/3-loop-protection.png)

### Duplicate detection
![Duplicate enquiry](docs/images/4-duplicate-check.png)