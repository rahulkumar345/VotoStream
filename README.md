# VoteStream — Real-Time Voting Platform

A scalable, real-time voting application demonstrating strong infrastructure engineering — Redis-backed vote processing, SSE live updates, JWT authentication, and live load testing.

## Architecture

```
┌─────────────┐     SSE      ┌──────────────┐     Redis Pub/Sub     ┌─────────┐
│   React UI  │◄────────────│  Flask API   │◄────────────────────►│  Redis  │
│  (Vite)     │  HTTP/JSON   │  (Waitress)  │  INCR/SADD/RPUSH     │         │
└─────────────┘              └──────┬───────┘                      └────┬────┘
                                    │                                    │
                              ┌─────▼──────┐                     ┌──────▼─────┐
                              │ PostgreSQL │◄────────────────────│  Flush     │
                              │            │   Batch INSERT      │  Worker    │
                              └────────────┘                     └────────────┘
```

**Vote Hot Path:** Vote → Redis INCR (atomic counter) → Redis SADD (dedup) → Redis RPUSH (buffer) → Redis PUBLISH (SSE broadcast)
**Cold Path:** Flush Worker → LPOP from Redis → Batch INSERT into PostgreSQL

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------| 
| Frontend | React + Vite | SPA with live results via SSE |
| Backend | Flask (Python) | REST API + SSE streaming |
| WSGI Server | Waitress | Production-quality, cross-platform WSGI server |
| Database | PostgreSQL 16 | Durable vote storage |
| Cache/Queue | Redis 7 | Atomic counters, dedup, pub/sub, rate limiting |
| Auth | JWT + bcrypt | Stateless authentication with token revocation |

## Quick Start

### Prerequisites
- Docker Desktop (for PostgreSQL + Redis)
- Python 3.11+
- Node.js 18+

### 1. Environment Setup
```bash
# Copy example env and adjust if needed (defaults work out of the box)
cp .env.example .env
```

### 2. Start Infrastructure
```bash
docker compose up -d
```
This starts PostgreSQL (port 5432) and Redis (port 6379).

### 3. Backend Setup
```bash
cd backend

# Create and activate virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS/Linux

# Install dependencies (includes Waitress, Flask, Redis, SQLAlchemy, etc.)
pip install -r requirements.txt

# Run the server (development mode — Flask dev server with hot reload)
python wsgi.py
```
The API runs on `http://localhost:5000`.

> **Production mode:** Set `FLASK_ENV=production` in `.env`, then run `python wsgi.py`. This uses Waitress (multi-threaded, production-quality).
>
> Alternatively, run Waitress directly:
> ```bash
> waitress-serve --port=5000 --threads=8 wsgi:app
> ```

### 4. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
The UI runs on `http://localhost:5173` (proxies `/api` to Flask).

### 5. Load Testing
```bash
cd backend
pip install aiohttp    # if not already installed
python load_tester.py --poll-id <POLL_ID> --voters 500 --duration 30
```

**Load tester options:**
| Flag | Default | Description |
|------|---------|-------------|
| `--url` | `http://127.0.0.1:5000` | Base API URL |
| `--poll-id` | (required) | Poll ID to vote on |
| `--voters` | 100 | Number of simulated voters |
| `--duration` | 30 | Test duration in seconds |
| `--concurrency` | 200 | Max concurrent requests |
| `--cleanup` | - | Delete all test users and exit |

## Environment Variables

All variables have sensible defaults. See [.env.example](.env.example) for reference.

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql://votestream:votestream_dev@localhost:5432/votestream` | PostgreSQL connection string |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string |
| `JWT_SECRET_KEY` | `change-me-in-production` | JWT signing secret |
| `JWT_ACCESS_TOKEN_EXPIRES_MINUTES` | `60` | Token lifetime |
| `RATE_LIMIT_VOTES_PER_MINUTE` | `10` | Per-IP vote rate limit |
| `FLUSH_INTERVAL_SECONDS` | `5` | Redis → PostgreSQL flush interval |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed CORS origins |
| `LOAD_TEST_SECRET` | `votestream-loadtest-secret` | Header secret for load tests |
| `FLASK_ENV` | `development` | Set to `production` for Waitress |

## API Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/api/auth/register` | No | Register a new user |
| POST | `/api/auth/login` | No | Login and get JWT |
| POST | `/api/auth/logout` | Yes | Revoke current JWT |
| GET | `/api/auth/me` | Yes | Get current user info |
| POST | `/api/polls` | Yes | Create a new poll |
| GET | `/api/polls` | Yes | List my polls |
| GET | `/api/polls/:id` | No | Get poll details |
| PATCH | `/api/polls/:id/close` | Yes | Close a poll (creator only) |
| POST | `/api/polls/:id/vote` | Yes | Cast a vote (rate limited) |
| GET | `/api/polls/:id/results` | No | Get current vote counts |
| GET | `/api/polls/:id/stream` | No | SSE stream of live results |
| GET | `/api/health` | No | Health check |

**Testing endpoints** (require `X-Load-Test` header):

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/testing/users` | List test users |
| POST | `/api/testing/users` | Create test users `{"count": 50}` |
| DELETE | `/api/testing/users` | Delete all test users |
| POST | `/api/testing/tokens` | Bulk-generate JWTs `{"count": 500}` |
| POST | `/api/testing/reset-poll/:id` | Clear Redis dedup for a poll |

## Key Engineering Decisions

1. **Redis for Hot Path** — Votes hit Redis atomically (O(1) INCR), not PostgreSQL. This decouples write throughput from DB capacity.

2. **Batch Flush Worker** — Background thread drains Redis buffers to PostgreSQL in batches. Tradeoff: small data loss window on crash vs. dramatically higher throughput.

3. **SSE over WebSockets** — Unidirectional data flow (server → client) makes SSE simpler and more efficient than WebSockets for this use case.

4. **JWT with Redis Blocklist** — Stateless auth for performance, with a Redis-backed blocklist for instant token revocation on logout.

5. **Waitress over Gunicorn** — Waitress is a production-quality pure-Python WSGI server that works cross-platform (Windows + Linux), unlike Gunicorn which is Linux-only.

6. **Sliding Window Rate Limiter** — Redis counter with TTL for per-IP rate limiting with automatic expiry.

7. **Defense-in-Depth Dedup** — Redis SET for fast dedup + PostgreSQL unique constraint as fallback. Two layers of protection.

## Project Structure

```
proj/
├── docker-compose.yml          # PostgreSQL + Redis
├── .env.example                # Environment variable reference
├── agents.md                   # AI coding standards
├── backend/
│   ├── wsgi.py                 # WSGI entrypoint (Waitress / Flask dev)
│   ├── load_tester.py          # Async load testing tool
│   ├── requirements.txt
│   └── app/
│       ├── __init__.py         # Flask app factory
│       ├── config.py           # Environment-based config
│       ├── core/
│       │   ├── database.py     # SQLAlchemy engine + sessions
│       │   ├── redis_client.py # Redis singleton
│       │   ├── security.py     # JWT + bcrypt utilities
│       │   ├── auth_middleware.py # @require_auth decorator
│       │   ├── rate_limiter.py # Sliding window rate limiter
│       │   └── exceptions.py   # Error hierarchy
│       ├── models/             # SQLAlchemy models
│       ├── schemas/            # Marshmallow validation
│       ├── services/           # Business logic layer
│       ├── api/                # Flask blueprints (routes)
│       └── workers/
│           └── flush_worker.py # Background batch DB writer
└── frontend/
    ├── vite.config.js          # Vite + API proxy
    └── src/
        ├── App.jsx             # Router + protected routes
        ├── context/AuthContext.jsx  # JWT auth state
        ├── hooks/useSSE.js     # SSE hook with reconnect
        ├── services/api.js     # Axios + JWT interceptor
        ├── components/Layout.jsx
        └── pages/
            ├── Login.jsx       # Login/Register
            ├── Dashboard.jsx   # My Polls
            ├── CreatePoll.jsx  # Create new poll
            ├── VotePage.jsx    # Cast a vote
            └── LiveResults.jsx # Real-time bar chart
```
