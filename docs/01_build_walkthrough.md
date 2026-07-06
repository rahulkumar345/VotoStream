# VoteStream — Build Walkthrough

## What Was Built

A full-stack real-time voting platform with a **Redis-centric scalability architecture** designed to demonstrate infrastructure engineering principles.

### Backend (Flask + Python)
- **App factory pattern** (`app/__init__.py`) — assembles Flask with structlog, CORS, global error handling
- **JWT authentication** (`app/api/auth.py`, `app/services/auth_service.py`) — register/login/logout with Redis token blocklist for logout invalidation
- **Poll management** (`app/api/polls.py`, `app/services/poll_service.py`) — CRUD with state machine transitions (`draft → active → closed`)
- **Redis vote pipeline** (`app/services/vote_service.py`):
  - `SADD` for dedup (one vote per user per poll)
  - `INCR` for atomic option + total counters
  - `RPUSH` to buffer list (for batch DB flush)
  - `PUBLISH` for SSE live updates
- **Flush worker** (`app/workers/flush_worker.py`) — background thread, every 5s pops from Redis buffer list and batch-inserts into PostgreSQL
- **SSE streaming** (`app/api/stream.py`, `app/services/stream_service.py`) — Redis Pub/Sub → Server-Sent Events for real-time results
- **Rate limiter** (`app/core/rate_limiter.py`) — Redis-based sliding window, per-IP
- **Marshmallow schemas** for input validation
- **Structured logging** via structlog (JSON format)

### Frontend (React + Vite)
- **Dark theme** with animated results bars
- **Auth context** with JWT interceptor (auto-attaches tokens to API calls)
- **Pages**:
  - Login/Register — form validation, error handling
  - Dashboard — lists user's polls with status badges
  - CreatePoll — dynamic option fields, submit to API
  - VotePage — option selection, submit vote
  - LiveResults — SSE streaming, animated bars, live vote counter

### Infrastructure
- **Docker Compose** — PostgreSQL 16 + Redis 7 containers
- **SQLAlchemy** with context-managed sessions
- **bcrypt** password hashing
- **dotenv** configuration management

### Data Flow Architecture

```
Browser Vote Click
       │
       ▼
  Flask API (JWT auth + rate limit)
       │
       ▼
  Redis SADD (dedup) ──→ reject if duplicate
       │
       ▼
  Redis Pipeline:
    INCR option counter
    INCR total counter
    RPUSH to buffer list
    PUBLISH to SSE channel
       │                    │
       ▼                    ▼
  Flush Worker          SSE Stream
  (every 5s)           (real-time)
       │                    │
       ▼                    ▼
  PostgreSQL           Connected
  (permanent            Browsers
   storage)
```

## Project Structure

```
proj/
├── backend/
│   ├── app/
│   │   ├── __init__.py          # App factory
│   │   ├── config.py            # Env-based config
│   │   ├── api/
│   │   │   ├── auth.py          # Register/login/logout
│   │   │   ├── polls.py         # Poll CRUD
│   │   │   ├── votes.py         # Vote submission
│   │   │   ├── stream.py        # SSE endpoint
│   │   │   └── testing.py       # Load test management
│   │   ├── core/
│   │   │   ├── auth_middleware.py
│   │   │   ├── database.py      # SQLAlchemy setup
│   │   │   ├── exceptions.py    # Error hierarchy
│   │   │   ├── rate_limiter.py  # Redis rate limiter
│   │   │   ├── redis_client.py  # Redis connection
│   │   │   └── security.py      # JWT + bcrypt
│   │   ├── models/
│   │   │   ├── user.py          # User model (is_test flag)
│   │   │   ├── poll.py          # Poll + Option models
│   │   │   └── vote.py          # Vote model
│   │   ├── schemas/             # Marshmallow validation
│   │   ├── services/            # Business logic layer
│   │   └── workers/
│   │       └── flush_worker.py  # Redis → PostgreSQL batch flush
│   ├── wsgi.py                  # Entry point
│   ├── load_tester.py           # Performance testing tool
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── pages/               # Login, Dashboard, CreatePoll, VotePage, LiveResults
│   │   ├── hooks/useSSE.js      # SSE custom hook
│   │   ├── services/api.js      # Axios API client
│   │   └── context/AuthContext.jsx
│   └── index.html
├── docker-compose.yml
├── .env
└── README.md
```

## Verification Results

| Check | Status |
|---|---|
| Frontend build (Vite) | ✅ 93 modules, 0 errors, 217KB gzip |
| Python module imports | ✅ All 10 modules pass |
| Docker services | ✅ PostgreSQL + Redis running |
| Load test (5,000 voters) | ✅ 100% success rate |

## How To Run

1. **Start infrastructure**: `docker compose up -d` (PostgreSQL + Redis)
2. **Backend**: `cd backend && pip install -r requirements.txt && python wsgi.py`
3. **Frontend**: `cd frontend && npm install && npm run dev`
4. **Open**: `http://localhost:5173`
5. **Load test**: `python load_tester.py --poll-id <ID> --voters 500 --duration 10`
