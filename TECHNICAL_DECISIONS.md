# Technical Decisions

## 1. SSE over WebSockets

**Question:** How do we push real-time vote updates to the frontend?

| Approach | Pros | Cons |
|----------|------|------|
| **Polling** | Simple, stateless | Wastes bandwidth, delayed updates, N clients = N×requests/sec |
| **WebSockets** | Bidirectional, fast | Overkill — clients never send data *back* through the socket, complex connection management, need sticky sessions for load balancing |
| **SSE (chosen)** | Native browser API, auto-reconnect built-in, works through proxies/CDNs, unidirectional = simpler | One-way only (server → client) |

**Why SSE wins here:** Our data flow is strictly unidirectional — the server pushes vote counts, the client just listens. SSE gives us real-time delivery with zero client-side library dependencies (native `EventSource` API), automatic reconnection on network drops, and compatibility with standard HTTP infrastructure. WebSockets would add complexity for a capability (client → server over the socket) we don't need — clients submit votes via regular HTTP POST.

---

## 2. Redis as the Hot Path (Not PostgreSQL)

**Problem:** If every vote writes directly to PostgreSQL, the database becomes the bottleneck. Under load, row-level locks on UPDATE statements serialize writes.

**Solution:** Votes hit Redis through an optimized 3-step flow:
1. `SADD` — dedup check (has this user voted before?) — standalone O(1) call
2. **Pipeline** (single round-trip): `INCR` option counter + `INCR` total + `RPUSH` buffer + `GET` × other option counts
3. `PUBLISH` — broadcast full results snapshot to SSE listeners

The poll's voteable status and option IDs are fetched in a **single combined DB query** (`get_poll_vote_context`) to minimize PostgreSQL round-trips on the hot path.

**Why Redis:** All pipeline operations are O(1) and execute in one network round-trip (~1ms). PostgreSQL would need: BEGIN → SELECT FOR UPDATE → INSERT → UPDATE counter → COMMIT (~15ms with locking). That's a 15× latency improvement per vote.

**Tradeoff:** If the server crashes between a Redis write and the flush-to-PostgreSQL, those buffered votes are lost. For a voting app, this is acceptable — we'd lose at most a few seconds of votes, and the Redis data (counters + dedup set) survives most restarts.

---

## 3. Batch Flush Worker (Write-Behind Pattern)

**Problem:** We still need votes in PostgreSQL for durability, but writing every vote individually would negate the Redis optimization.

**Solution:** A background thread (`flush_worker.py`) runs every 5 seconds:
1. `LPOP` up to 500 vote records from the Redis buffer list
2. Batch `INSERT` them into PostgreSQL (single transaction)
3. Duplicates hit the `UNIQUE(poll_id, user_id)` constraint and are silently skipped

**Why batch:** One INSERT with 500 rows is *dramatically* faster than 500 individual INSERTs. The flush worker amortizes the PostgreSQL overhead across hundreds of votes.

---

## 4. Defense-in-Depth Deduplication

**Layer 1 — Redis SET:** `SADD poll:{id}:voters {user_id}` returns 0 if the user already voted → reject immediately (O(1), in-memory).

**Layer 2 — PostgreSQL UNIQUE constraint:** `UNIQUE(poll_id, user_id)` on the votes table catches anything that slips through (race conditions, Redis restarts).

**Why two layers:** Redis is fast but volatile. PostgreSQL is durable but slow. Using both gives us the speed of in-memory dedup with the safety net of a database constraint.

---

## 5. JWT with Redis Blocklist (Not Sessions)

**Alternatives considered:**
- **Server-side sessions:** Require sticky sessions or a shared session store. Adds state to the API layer.
- **JWT only:** Stateless and scalable, but tokens can't be revoked until expiry.
- **JWT + Redis blocklist (chosen):** Stateless by default, instant revocation on logout by adding the token's JTI to a Redis SET with TTL matching the token's remaining lifetime.

**Why this works:** 99% of requests just verify the JWT signature (no Redis call). Only logout and the `@require_auth` middleware check the blocklist — a single `SISMEMBER` call (O(1)).

---

## 6. Waitress over Gunicorn

**Problem:** Gunicorn is Linux-only. Our development environment is Windows.

**Solution:** Waitress — a production-quality, pure-Python WSGI server that works cross-platform.

**Tradeoff:** Waitress uses threads (not async workers), so each SSE connection holds a thread. We mitigate this with a high thread count (50) and heartbeat-based dead connection cleanup.

**In production:** We'd swap to Uvicorn + FastAPI (async) or put SSE behind a dedicated Node.js/Go service to handle thousands of concurrent connections without thread-per-connection overhead.

---

## 7. Frontend State Architecture

### No Global State Library Needed
We use React Context for auth state and local component state for everything else. No Redux, no Zustand — the app's state is simple enough:
- **Auth state** → `AuthContext` (user object, login/logout methods)
- **Poll data** → local `useState` in each page component
- **Live results** → `useSSE` hook feeds data into `LiveResults` component

### SSE Without UI Jank
Each SSE message carries the **full results snapshot** (all option counts + total). The frontend updates state directly from the SSE payload — no extra HTTP request needed. This means:
- Zero additional API calls during live updates (5,000 votes = 5,000 SSE messages, 0 HTTP requests)
- UI always reflects the latest server state
- React batches `setResults()` calls, so even rapid-fire votes produce smooth bar animations
- The initial page load still uses `GET /results` to bootstrap state before SSE connects

### CSS Transitions for Perceived Performance
The vote bar widths use `transition: width 0.4s cubic-bezier(...)` — so when 100 votes arrive in 1 second, the bars animate smoothly rather than jumping. The user sees fluid motion even under extreme load.

### Auto-Reconnect Pattern
The `useSSE` hook handles connection drops gracefully:
1. `onerror` fires → set `isConnected = false` → show "Connecting..." indicator
2. Wait 3 seconds → reconnect → `onopen` fires → show "Live" indicator
3. `useRef` prevents stale closures and multiple reconnection attempts

---

## 8. Axios Interceptors for Auth Flow

**Request interceptor:** Automatically attaches the JWT from `localStorage` to every API call. Components never need to think about auth headers.

**Response interceptor:** Catches 401 responses globally. If the server rejects a token (expired, revoked), the interceptor clears localStorage and redirects to `/login`. This handles token expiry without every component needing error-handling logic for auth failures.

---

## 9. Rate Limiting Strategy

**Mechanism:** Redis counter per IP address with TTL-based sliding window.
- Key: `rate:{ip}:{minute_bucket}`
- On each vote: `INCR` the counter, check against limit (default: 10/min)
- Counter auto-expires via `EXPIRE` command

**Why IP-based (not user-based):** Prevents abuse from both authenticated users and script-based attacks. A malicious user creating multiple accounts would still be rate-limited by their IP.

**Load test bypass:** The `X-Load-Test` header (with a secret) skips rate limiting during performance testing. This is disabled in production via environment variable.

---

## 10. Error Handling Philosophy

**Services:** Raise `AppError` subclasses (`ValidationError`, `ConflictError`, `NotFoundError`, `AuthError`) for all business errors. These propagate to Flask's global error handler, which converts them to structured JSON responses with appropriate HTTP status codes.

**Unexpected errors:** Caught by try/except, logged with full context via `structlog`, and re-raised or returned as `None`. The global 500 handler ensures the client always gets a clean JSON error, never a stack trace.

**Why this pattern:** Business errors are expected (user voted twice, poll is closed). They should be explicit, typed, and handled consistently. Infrastructure errors (Redis down, DB timeout) are unexpected — we log them with full context for debugging and return a generic 500.
