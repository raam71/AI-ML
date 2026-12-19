# Job Pulse Pipeline

Job Pulse Pipeline collects recent job listings from multiple sources, enriches
them with descriptions and structured AI metadata, and helps job seekers create
job-specific resume PDFs. It consists of a FastAPI backend and a React + Vite
frontend, with SQLite for local persistence.

## Features

- Ingests jobs from LinkedIn guest listings, Remotive, and Arbeitnow.
- Stores raw ingestion records, normalized jobs, and an audit history of runs.
- Fetches LinkedIn job descriptions and extracts skills, seniority,
  `experience_required`, and work mode through an OpenAI-compatible LLM API.
- Provides job search and filters for source, role, company, location, keywords,
  experience, work mode, posting date, and description status.
- Supports user registration and JWT login, with separate admin and user
  workspaces.
- Lets users save a private base resume and generate a cached tailored resume
  for each job, with a match score and PDF download.
- Restricts ingestion, enrichment, and pipeline-run history to admins.

## Architecture

```text
app/
  main.py                 FastAPI routes and application startup
  models.py               SQLAlchemy models
  schemas.py              API request and response models
  security.py             Password hashing, JWTs, and admin authorization
  database.py             SQLite engine and additive schema migration
  pipeline/
    sources.py            Remotive and Arbeitnow API connectors
    extract.py            LinkedIn listing extraction
    transform.py          Job normalization
    load.py               SQLite persistence and upserts
    enrich.py             Job description fetching
    ai_extract.py         LLM metadata and resume-tailoring helpers
web/
  src/api.ts              Frontend API client
  src/App.tsx             React application and role-specific UI
```

The application creates its SQLite tables when the API starts. The default
database is `jobs_pipeline.db` in the current working directory.

## Requirements

- Python 3.10 or later
- Node.js and npm
- A Groq API key (or another compatible LLM API key) for AI metadata extraction
  and hosted resume tailoring

Without an LLM key or if hosted tailoring fails, resume generation can use the
local fallback, which reorders existing resume bullets based on the job
description without adding candidate facts.

## Configuration

Create a local `.env` from the example:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set these values in `.env`:

| Variable | Purpose |
| --- | --- |
| `JWT_SECRET_KEY` | Random signing key; use at least 32 characters. |
| `ADMIN_EMAIL` | Email for the admin account seeded at API startup. |
| `ADMIN_PASSWORD` | Password for the seeded admin account. |
| `GROQ_API_KEY` | API key for Groq; alternatively, use `LLM_API_KEY`. |
| `LLM_BASE_URL` | OpenAI-compatible API base URL; defaults to Groq. |
| `LLM_MODEL` | Model name; defaults to `llama-3.3-70b-versatile`. |
| `LLM_PROMPT_VERSION` | Prompt version recorded with extracted metadata. |

Generate a signing key locally, for example:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

The admin account is created or promoted from `ADMIN_EMAIL` and
`ADMIN_PASSWORD` when the backend starts. Public registration always creates a
regular `user` account. Keep `.env` private; it is excluded by `.gitignore`.
The `.env.example` file contains placeholders only.

Resume tailoring sends the user's base resume and the selected job description
to the configured LLM provider when hosted tailoring is available. Do not save
information in a resume unless you are comfortable processing it through that
provider.

## Run locally

Open two terminals in the project root.

### 1. Start the API

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The interactive API documentation is available at
<http://127.0.0.1:8000/docs>.

### 2. Start the frontend

```powershell
Set-Location .\web
npm ci
npm run dev -- --host 127.0.0.1
```

Open <http://127.0.0.1:5173>. By default, the frontend connects to the API at
`http://127.0.0.1:8000`. To use another API URL, set `VITE_API_BASE` in a local
`web/.env.local` file before starting Vite.

## Typical workflow

### Admin

1. Sign in with the account configured through `ADMIN_EMAIL` and
   `ADMIN_PASSWORD`.
2. Run ingestion to collect recent jobs.
3. Enrich descriptions and then run AI metadata extraction.
4. Review pipeline status and recent runs in the admin workspace.

The UI requests batches of up to 15 jobs for enrichment and AI extraction.
Source availability, rate limits, and job-board changes can affect results.
There is no background scheduler; pipeline runs are started manually.

### User

1. Register or sign in.
2. Save a base resume in the application profile.
3. Search jobs and filter by role, source, experience, work mode, and other
   criteria.
4. Choose **Tailor & Download PDF** on a job with an available description.
5. The generated resume is cached for that user and job; repeat requests reuse
   the cached result. Each user's resume downloads are private to that user.

## API overview

| Method | Endpoint | Access | Purpose |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | Public | Create a user account and issue a token. |
| `POST` | `/auth/login` | Public | Sign in and issue a token. |
| `GET` | `/users/me` | User | Read the current user profile. |
| `PUT` | `/users/me/resume` | User | Save the current user's base resume. |
| `POST` | `/pipelines/run-all` | Admin | Ingest across supported sources. |
| `POST` | `/pipelines/enrich` | Admin | Fetch pending LinkedIn descriptions. |
| `POST` | `/pipelines/ai-enrich` | Admin | Extract structured job metadata. |
| `GET` | `/pipelines/runs` | Admin | View pipeline-run history. |
| `GET` | `/jobs` | Public | List jobs with optional filters. |
| `GET` | `/jobs/{job_id}` | Public | Get job details and description. |
| `GET` | `/jobs/stats` | Public | Get job and enrichment statistics. |
| `POST` | `/resumes/tailor/{job_id}` | User | Generate or retrieve a tailored resume. |
| `GET` | `/resumes/{resume_id}/download` | Owner | Download the tailored PDF. |

User-specific routes require an `Authorization: Bearer <token>` header. A
regular user receives `403 Forbidden` when calling admin-only pipeline routes.
Resume downloads are scoped to the authenticated owner.

The jobs list defaults to 10 results. Optional query parameters include
`days`, `company`, `source`, `role`, `location`, `description_status`,
`keywords`, `experience`, `work_mode`, and `limit`.

## Validation

Build and type-check the frontend:

```powershell
Set-Location .\web
npm run build
```

Run the frontend linter:

```powershell
npm run lint
```

No dedicated backend test suite is currently included. Use the API docs for
manual endpoint checks. Live ingestion and hosted AI requests depend on
availability and credentials of the configured external services.
