# VoteStream — Optimization Journey

A step-by-step log of every performance iteration, the reasoning behind each change, and measured results.

---

## Baseline Architecture

The initial VoteStream stack:
- **Backend**: Flask dev server (single-threaded Werkzeug)
- **Vote pipeline**: 6+ sequential Redis round-trips per vote
- **Load tester**: Creates new users every run, individual login per user, no rate limit bypass

---

## Iteration 1: First Load Tests (Baseline)

**Test**: 100 voters, Flask dev server, 10 votes/min rate limit per IP

| Metric | Result |
|---|---|
| Voters | 100 |
| Successful | 91 |
| Errors | 9 (all `429 RATE_LIMITED`) |
| RPS | 145 |
| Avg Latency | 1,143ms |

**Problem identified**: All 100 voters share the same IP (`127.0.0.1`), so the per-IP rate limiter kicks in after 10 votes/minute. At 400 voters, 323 out of 400 were rate-limited (80.8% failure rate).

---

## Iteration 2: Rate Limit Bypass + Test User Pooling

**Discussion**: All errors were rate limit hits. User asked "can we not bypass the rate limit?" and pointed out creating new test users every run was wasteful — should persist them.

**Changes made**:
- **`is_test` flag on User model** — Industry-standard boolean column to mark synthetic/load-test accounts. Added via `ALTER TABLE users ADD COLUMN is_test BOOLEAN NOT NULL DEFAULT FALSE`
- **`LOAD_TEST_SECRET` config** — shared secret between load tester and backend
- **Rate limit bypass** — Vote route checks `X-Load-Test` header; if it matches the secret, rate limiting is skipped entirely
- **Testing API** — New blueprint at `/api/testing/` with:
  - `GET /users` — list existing test users
  - `POST /users` — create N test users (finds highest index, continues from there)
  - `DELETE /users` — remove all test users
  - `POST /reset-poll/<id>` — clear Redis dedup sets so same users can re-vote on same poll
- **Rewritten load tester** — checks existing test user pool, creates only the difference needed

**DB Cleanup**: Deleted 1,200 old test users + 242 orphaned votes. 2 real users remained.

**Result**: 100% success rate (0 rate limit errors), test users persist across runs, same poll reusable.

---

## Iteration 3: Waitress WSGI Server (Windows alternative to Gunicorn)

**Discussion**: User asked about running Gunicorn locally. Key discovery: **Gunicorn is Linux-only** — it uses `fork()` to spawn workers, which Windows doesn't support. Waitress was chosen as the cross-platform alternative.

**Key concept — Gunicorn vs Waitress**:
- Gunicorn: Pre-fork model, multiple worker processes, Linux/macOS only
- Waitress: Thread-based, cross-platform, production-ready WSGI server
- Flask dev server: Single-threaded, auto-reload, development only

**Changes made**:
- Installed `waitress` package
- Removed `Connection: keep-alive` header from SSE endpoint — this is a "hop-by-hop" header that Waitress rejects per PEP 3333 (WSGI spec). SSE works without it.
- Run command: `waitress-serve --port=5000 --threads=16 wsgi:app`

**Result**: No measurable RPS improvement — this was the clue that the bottleneck was NOT the web server (see Iteration 5).

---

## Iteration 4: Bulk Token Generation

**Discussion**: 5,000 users × individual login calls = ~60 seconds of setup overhead. Each login hits bcrypt password verification (intentionally slow — that's the point of bcrypt for security). User asked for a workaround.

**Three options discussed**:
1. Cache JWTs to a local file — reuse tokens across runs
2. **Generate JWTs server-side in bulk** ← chosen (cleanest)
3. Skip auth entirely for load testing (less realistic)

**Key concept — Why login is slow**:
- bcrypt is designed to be computationally expensive (~10ms per hash)
- 5,000 logins × 10ms bcrypt = ~50 seconds just for password verification
- Bulk token generation bypasses bcrypt entirely — signs JWTs directly

**Changes made**:
- `POST /api/testing/tokens` endpoint — takes `{"count": 5000}`, queries test users from DB, signs JWTs without password verification
- Load tester calls this single endpoint instead of 5,000 individual `/api/auth/login` requests

**Result**: Setup time **~60 seconds → ~2 seconds** for 5,000 users.

---

## Iteration 5: Redis Pipeline Optimization (The Big Win)

**Discussion**: User tested Waitress with 8 threads vs 16 threads — no difference. This led to a root cause analysis of where time was actually being spent.

**Key concept — Python's GIL (Global Interpreter Lock)**:
- Python only allows one thread to execute Python bytecode at a time
- Threads help when they're *waiting* on I/O (network, disk), but actual Python processing is serialized
- So 16 Waitress threads ≈ 8 threads when the bottleneck is Python code, not I/O wait

**Root cause — sequential Redis round-trips**:

Before optimization, each vote made 8 sequential Redis calls:
```
1. redis.sadd()           → round-trip 1 (dedup check)
2. redis.incr()           → round-trip 2 (option counter)
3. redis.incr()           → round-trip 3 (total counter)
4. redis.rpush()          → round-trip 4 (buffer for DB flush)
5-7. get_live_results()   → round-trips 5, 6, 7 (re-read ALL option counts + total)
8. redis.publish()        → round-trip 8 (SSE notification)
```

Each round-trip ~1ms → ~14ms per vote → `1000 / 14 ≈ 71 RPS` — **exactly matched the measured 71 RPS**.

**Key concept — Redis Pipeline**:
- Normal: send command → wait for response → send next command → wait... (sequential)
- Pipeline: send all commands at once → receive all responses at once (batched)
- Reduces N round-trips to 1 round-trip

**Key concept — Skipping `get_live_results` per vote**:
- After every single vote, the old code re-read ALL option counts from Redis just to publish the full results to SSE
- But we already *know* the new counts from the INCR we just did!
- Solution: publish a lightweight `{"type": "vote_update"}` notification; frontend fetches fresh results via REST when notified

**After optimization — 2 round-trips per vote**:
```
1. redis.sadd()                                    → round-trip 1 (must stay separate for dedup)
2. pipe.incr() + incr() + rpush() + publish()      → round-trip 2 (ALL batched)
```

**Result**:

| Metric | Before | After | Improvement |
|---|---|---|---|
| RPS | 71 | **130** | **1.83x** |
| Avg Latency | 6,678ms | **1,497ms** | **4.5x faster** |
| P95 Latency | 7,683ms | **1,749ms** | **4.4x faster** |

---

## Iteration 6: Concurrency Tuning + CLI Flag

**Discussion**: Semaphore was set via env variable, user wasn't sure it was taking effect. Made it a proper `--concurrency` CLI flag visible in the output banner.

**Key concept — Semaphore**:
- A synchronization primitive that limits concurrent access
- Like a bouncer at a club: only N people inside at a time
- `asyncio.Semaphore(200)` → max 200 HTTP requests in-flight simultaneously
- Without it, 5,000 voters would try to open 5,000 simultaneous connections → OS runs out of sockets

**Key concept — Backpressure**:
- When you send more work than a system can handle, it queues up
- Higher concurrency ≠ higher throughput past a certain point
- Demonstrated empirically:

| Concurrency | RPS | Avg Latency | Observation |
|---|---|---|---|
| 150 | 122 | **1,207ms** | Lowest latency |
| 200 | **130** | 1,497ms | Highest throughput |
| 500 | 119 | 3,978ms | **Backpressure** — too many requests queuing for 16 threads |

**Rule of thumb**: Optimal concurrency ≈ 10-15x server thread count.

---

## Files Changed (All Iterations)

| File | Changes |
|---|---|
| `backend/app/models/user.py` | Added `is_test` boolean column |
| `backend/app/config.py` | Added `LOAD_TEST_SECRET` |
| `backend/app/api/votes.py` | Rate limit bypass via `X-Load-Test` header |
| `backend/app/api/testing.py` | New: test user CRUD, reset-poll, bulk tokens |
| `backend/app/services/vote_service.py` | Redis pipeline, incremental publish |
| `backend/app/api/stream.py` | Removed hop-by-hop `Connection` header |
| `frontend/src/pages/LiveResults.jsx` | Fetch results on SSE notification |
| `backend/load_tester.py` | Full rewrite: user pooling, bulk tokens, --concurrency flag |
| `backend/app/__init__.py` | Registered testing blueprint, added config |

---

## Interview-Ready Key Takeaways

1. **Profiling before optimizing** — We discovered the real bottleneck (Redis round-trips) only after ruling out the web server (Waitress threads made no difference)
2. **Redis pipelining** is a massive win when you have multiple sequential operations
3. **GIL means threads don't help with CPU-bound Python** — they only help with I/O wait
4. **Backpressure is real** — more concurrency can actually make things slower
5. **bcrypt is intentionally slow** — that's a security feature, not a bug. Design around it for load testing
6. **Incremental updates > full state reads** — don't re-read everything when you already know what changed
