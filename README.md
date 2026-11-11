# Semantic Protection Pipeline

A modular four-agent application that transforms a user's prompt, evaluates disclosure risk, sends only an accepted transformed prompt to an external solver, and reconstructs the answer under explicit constraints.

## Pipeline

1. **Agent 1 — Transformer:** creates a generalized prompt and a structured transformation record.
2. **Agent 2 — Leakage Judge:** evaluates whether the transformed prompt could reveal the original prompt. A score below the configured threshold is accepted.
3. **Agent 3 — Solver:** receives only the accepted transformed prompt.
4. **Agent 4 — Reconstructor:** uses the original prompt and Agent 1's transformation record to map the answer back, without inventing unsupported facts.
5. **Chat API/UI:** returns the final answer and exposes run status/history.

The Judge score is a model estimate, not a calibrated statistical probability or a security guarantee. Treat it as one defense layer and validate it with adversarial tests.

## Requirements

- Python 3.10+
- An OpenAI-compatible model endpoint for each configured provider
- API credentials in environment variables

## Quick start (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Edit `config.yaml`:
- Set each agent's `provider` and `model`.
- Set provider `base_url`.
- Set `api_key_env` to the name of an environment variable containing the secret.

Set the key for the current PowerShell session:

```powershell
$env:COMPANY_API_KEY = "your-api-key"
```

Run the application:

```powershell
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000> for the chat UI and <http://127.0.0.1:8000/docs> for the API docs.

## Run tests

```powershell
pytest
```

Tests use fake model responses and do not require API credentials or network access.

## API

- `POST /api/v1/chats` — create a chat.
- `GET /api/v1/chats/{chat_id}` — chat metadata and messages.
- `POST /api/v1/chats/{chat_id}/messages` — execute the pipeline.
- `GET /api/v1/runs/{run_id}` — inspect a run and its attempts.

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/chats \
  -H "Content-Type: application/json" \
  -d '{"user_id":"demo-user","title":"First chat"}'
```

Then send a message using the returned `chat_id`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/chats/CHAT_ID/messages \
  -H "Content-Type: application/json" \
  -d '{"content":"Explain how to improve a process without exposing company details."}'
```

## Data and memory model

- `users`: application-level user identity.
- `chats`: conversation boundary.
- `messages`: user and assistant messages.
- `agent_memories`: JSON memory scoped to a user, a chat, or both.
- `pipeline_runs`: one end-to-end execution.
- `agent_attempts`: per-agent inputs, outputs, structured records, and decisions.

The demo UI accepts a `user_id` field. In production, replace this with an authenticated identity from your authentication layer. Never trust a user ID supplied directly by an unauthenticated browser.

## Important security notes

1. The original prompt is stored locally for reconstruction. Protect the SQLite file, host, backups, logs, and disk.
2. The solver must never receive the original prompt, transformation rationale, or private memory unless explicitly required.
3. Do not log API keys or raw prompts in reverse-proxy/access logs.
4. Agent 4's prompt instructs it not to invent information, but an LLM cannot enforce that guarantee. Add deterministic validation, structured outputs, human review for high-impact use, and adversarial tests before production.
5. A score under 20 is not proof of non-disclosure. Consider a calibrated evaluator, multiple attack models, and red-team test sets.
6. This initial version stores sensitive originals in SQLite. For real deployments, add encryption at rest, access control, retention policies, and key management.

## Project structure

```text
app/
  agents/          Agent implementations and prompts
  api/             HTTP routes and request/response schemas
  core/            Configuration and dependency wiring
  database/        SQLAlchemy models and session handling
  memory/          Scoped memory repository
  providers/       Model provider abstraction and registry
  services/        Pipeline orchestration
  static/          Minimal chat frontend
  skills/          Skill files loaded by agents
tests/
  unit/
  integration/
docs/
```

See `docs/ARCHITECTURE.md` and `docs/DEVELOPMENT.md`.

### Provider trust boundary

Agent 2 (Judge) and Agent 4 (Reconstructor) receive the original prompt in this design. Their providers must therefore be local or explicitly trusted for sensitive data. Agent 3 is the external solver and receives only the accepted transformed prompt. Configure separate providers/models for these agents in `config.yaml`.
