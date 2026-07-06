# Commands Cheat Sheet

## Docker
```bash
docker compose up -d          # Start PostgreSQL + Redis
docker compose down            # Stop everything
docker compose down -v         # Stop + delete all data
```

## Backend
```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python wsgi.py                 # Start server (port 5000)
```

## Frontend
```bash
cd frontend
npm install
npm run dev                    # Start dev server (port 5173)
```

## Database (psql)
```bash
docker exec -it votestream-db psql -U votestream -d votestream
```
```sql
-- List all polls
SELECT id, title, status FROM polls;

-- List all users (non-test)
SELECT id, email, display_name FROM users WHERE is_test = false;

-- Delete a poll (delete votes first)
DELETE FROM votes WHERE poll_id = '<POLL_ID>';
DELETE FROM polls WHERE id = '<POLL_ID>';

-- Delete all test users + their votes
DELETE FROM votes WHERE user_id IN (SELECT id FROM users WHERE is_test = true);
DELETE FROM users WHERE is_test = true;

-- Count votes for a poll
SELECT COUNT(*) FROM votes WHERE poll_id = '<POLL_ID>';

-- Exit psql
\q
```

## Redis
```bash
docker exec -it votestream-redis redis-cli
```
```
KEYS poll:*                              # List all poll keys
DEL poll:<POLL_ID>:total                 # Delete vote total
KEYS poll:<POLL_ID>:*                    # All keys for a poll
FLUSHDB                                  # Delete ALL Redis data
```

## Reset a Poll (votes in Redis + dedup)
```bash
curl -X POST http://localhost:5000/api/testing/reset-poll/<POLL_ID> -H "X-Load-Test: votestream-loadtest-secret"
```

## Load Testing
```bash
cd backend
python load_tester.py --poll-id <POLL_ID> --voters 500 --duration 30
python load_tester.py --cleanup   # Delete all test users
```

## Ngrok (expose frontend publicly)
```bash
ngrok http 5173
```
