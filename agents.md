# VoteStream — AI Coding Standards

> These rules apply to **all Python code** in the backend, and should be enforced by AI agents generating or modifying code. Frontend (React/JS) follows standard ESLint conventions.

---

## 1. Variable Naming — Collections

All collection variables **must** have a type-indicating suffix:

| Type | Suffix | Example |
|------|--------|---------|
| `list` / `array` | `_list` | `user_list`, `poll_option_list`, `vote_record_list` |
| `set` | `_set` | `valid_option_id_set`, `voter_id_set` |
| `dict` | `_dict` | `option_count_dict`, `poll_result_dict`, `token_payload_dict` |
| `tuple` | `_tuple` | `coordinate_tuple` |

```python
# ✅ Good
email_list = session.query(User.email).all()
valid_option_id_set = {opt.id for opt in poll.options}
option_count_dict = {"opt_1": 42, "opt_2": 58}

# ❌ Bad
emails = session.query(User.email).all()
valid_options = {opt.id for opt in poll.options}
options = {"opt_1": 42, "opt_2": 58}
```

---

## 2. Variable Naming — No Generic Names

**Never** use generic names like `data`, `info`, `result`, `item`, `list`, `obj`, `temp`, `val`, `payload`. The variable name must describe **what** the data is, even if slightly longer.

```python
# ✅ Good
registration_input = _register_schema.load(request.get_json() or {})
poll_snapshot = poll.to_dict()
vote_confirmation = {"poll_id": poll_id, "message": "Vote recorded"}

# ❌ Bad
data = _register_schema.load(request.get_json() or {})
result = poll.to_dict()
info = {"poll_id": poll_id, "message": "Vote recorded"}
```

---

## 3. Boolean Variables — `is_`, `has_`, `should_`, `can_` Prefix

All boolean variables **must** start with a descriptive prefix:

```python
# ✅ Good
is_already_voted = not redis.sadd(voters_key, user_id)
is_load_test = load_test_header == load_test_secret
has_expired = datetime.now(timezone.utc) >= poll.closes_at
should_bypass_rate_limit = is_load_test and load_test_secret
can_close = poll.status == "active"

# ❌ Bad
already_voted = not redis.sadd(voters_key, user_id)
load_test = load_test_header == load_test_secret
expired = datetime.now(timezone.utc) >= poll.closes_at
```

---

## 4. Boolean-Returning Functions — `check_is_`, `check_should_`, `check_has_` Prefix

Functions that return a boolean **must** be named with a `check_` prefix followed by the boolean prefix:

```python
# ✅ Good
def check_is_poll_voteable(poll_id: str) -> bool: ...
def check_is_password_valid(plain: str, hashed: str) -> bool: ...
def check_has_user_voted(poll_id: str, user_id: str) -> bool: ...
def check_can_transition_to(self, new_status: str) -> bool: ...

# ❌ Bad
def is_poll_voteable(poll_id: str) -> bool: ...
def verify_password(plain: str, hashed: str) -> bool: ...
def has_voted(poll_id: str, user_id: str) -> bool: ...
```

---

## 5. Error Handling — Production Flask Pattern

This project uses a **three-layer error handling architecture**:

### Layer 1: Services raise `AppError` subclasses for business errors

Services intentionally raise typed exceptions (`NotFoundError`, `ConflictError`, `AuthError`, `ValidationError`) for **expected** error cases. These propagate up to the global error handler.

```python
# ✅ Correct — raise typed exception for business error
def register_user(email: str, password: str, display_name: str) -> dict | None:
    """Register a new user."""
    try:
        with get_session() as session:
            existing_user = session.query(User).filter(User.email == email).first()
            if existing_user:
                raise ConflictError("An account with this email already exists")
            # ... create user ...
            logger.info("auth_service.register_user.success", user_id=user.id)
            return user.to_dict()
    except AppError:
        raise  # Let business errors propagate to global handler
    except Exception as unexpected_error:
        logger.error("auth_service.register_user.failed",
                     error=str(unexpected_error), email=email)
        return None  # Unexpected failure → return None
```

### Layer 2: Global error handler converts exceptions to HTTP responses

Already in `app/__init__.py` — catches `AppError` hierarchy and returns proper JSON with correct status codes (401, 404, 409, 422, 429). Also catches unexpected `Exception` as 500.

### Layer 3: Callers handle `None` returns

When a function returns `None` due to an unexpected error, the caller must handle it:

```python
# ✅ Correct — caller checks for None
user_response_dict = auth_service.get_user_by_id(g.user_id)
if not user_response_dict:
    return {"success": False, "data": None, "error": "User not found"}, 404
```

### Rules

1. **Every function** must have a try/except block (except trivial `to_dict()` methods)
2. **`AppError` subclasses** (business errors): re-raise — they carry status codes and error context
3. **Unexpected exceptions**: log with `"filename.function_name.failed"` format, then return `None`
4. **Never return magic values** like `0`, `-1`, `False` for errors — always return `None` to signal failure
5. **Callers** must check for `None` returns and handle gracefully
6. The logging message must include **file name** and **function name** (e.g., `"auth_service.register_user.failed"`)

---

## 6. Logging — Structured and Contextual

All logging **must** use `structlog` with structured key-value pairs. Every log message **must** include:

1. **Location identifier**: `"filename.function_name.event"` format
2. **Relevant context**: IDs, counts, error messages — NOT raw objects

```python
# ✅ Good
logger.info("vote_service.cast_vote.success",
            poll_id=poll_id, option_id=option_id, user_id=user_id)
logger.error("poll_service.create_poll.failed",
             error=str(e), creator_id=creator_id)
logger.warning("flush_worker.flush_buffer.invalid_record",
               buffer_key=buffer_key, record=record)

# ❌ Bad — no location, no context
logger.info("vote cast")
logger.error("something went wrong")
```

---

## 7. Function Documentation

All functions must have a docstring explaining:
- What it does (one line)
- Args (if not obvious)
- Returns (if not obvious)
- Raises (all custom exceptions)

---

## 8. Imports

- Standard library → third-party → local, separated by blank lines
- No wildcard imports (`from x import *`)
- Avoid circular imports with local imports when necessary (document the reason)

---

## 9. Code Organization

- **API routes** (`api/`) — thin handlers, validation + delegation to services
- **Services** (`services/`) — all business logic
- **Models** (`models/`) — data models + serialization
- **Core** (`core/`) — infrastructure utilities (database, Redis, auth, security)
- **Workers** (`workers/`) — background tasks

No business logic in API routes. No HTTP concerns in services.
