"""VoteStream Load Tester — simulates concurrent voters for performance testing.

Usage:
    python load_tester.py --poll-id <id> --voters 500 --duration 30

This script:
1. Checks for existing test users in the DB (via /api/testing/users)
2. Creates only the additional users needed to reach the requested count
3. Logs each user in to obtain JWTs
4. Fires concurrent vote requests using asyncio + aiohttp (rate-limit bypassed)
5. Reports live throughput metrics (RPS, latency, errors)

Test users persist across runs — the pool grows as needed, never shrinks unless you 
use --cleanup to remove all test users.
"""

import argparse
import asyncio
import os
import random
import time
import sys

import aiohttp


# Shared load test secret — must match backend's LOAD_TEST_SECRET config
LOAD_TEST_SECRET = "votestream-loadtest-secret"
TEST_PASSWORD = "LoadTest123!"


class LoadTester:
    """Concurrent vote load tester with JWT authentication and user pooling."""

    def __init__(self, base_url: str, poll_id: str, num_voters: int, duration: int, concurrency: int = 200):
        self.base_url = base_url.rstrip("/")
        self.poll_id = poll_id
        self.num_voters = num_voters
        self.duration = duration
        self.concurrency = concurrency

        # Metrics
        self.sent = 0
        self.success = 0
        self.duplicates = 0
        self.errors = 0
        self.error_details = {}
        self.latencies = []
        self.start_time = None

        # Users with tokens ready to vote
        self.users = []

    def _headers(self):
        """Common headers with load test secret."""
        return {"X-Load-Test": LOAD_TEST_SECRET}

    async def setup(self):
        """Ensure enough test users exist and obtain JWTs."""
        print(f"\n{'='*60}")
        print(f"VoteStream Load Tester")
        print(f"{'='*60}")
        print(f"Target:      {self.base_url}")
        print(f"Poll ID:     {self.poll_id}")
        print(f"Voters:      {self.num_voters}")
        print(f"Concurrency: {self.concurrency}")
        print(f"Duration:    {self.duration}s")
        print(f"{'='*60}\n")

        # Fetch poll to get option IDs
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{self.base_url}/api/polls/{self.poll_id}",
                headers=self._headers(),
            ) as resp:
                data = await resp.json()
                if not data.get("success"):
                    print(f"ERROR: Could not fetch poll: {data}")
                    sys.exit(1)
                self.option_ids = [opt["id"] for opt in data["data"]["options"]]
                print(f"Poll '{data['data']['title']}' — {len(self.option_ids)} options")

        # Check existing test user pool
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{self.base_url}/api/testing/users",
                headers=self._headers(),
            ) as resp:
                pool_data = await resp.json()
                if not pool_data.get("success"):
                    print(f"ERROR: Could not fetch test users: {pool_data}")
                    sys.exit(1)

                existing_count = pool_data["data"]["count"]
                existing_users = pool_data["data"]["users"]
                print(f"\nTest user pool: {existing_count} existing users")

        # Create more users if needed
        needed = max(0, self.num_voters - existing_count)
        if needed > 0:
            print(f"Creating {needed} additional test users...")
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/api/testing/users",
                    json={"count": needed},
                    headers=self._headers(),
                ) as resp:
                    create_data = await resp.json()
                    if not create_data.get("success"):
                        print(f"ERROR: Could not create test users: {create_data}")
                        sys.exit(1)
                    print(f"Created {create_data['data']['created']} new test users")

            # Re-fetch the full pool
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/api/testing/users",
                    headers=self._headers(),
                ) as resp:
                    pool_data = await resp.json()
                    existing_users = pool_data["data"]["users"]
        else:
            print(f"Pool has enough users, no new users needed")

        # Take only as many as we need
        selected_users = existing_users[:self.num_voters]
        print(f"Using {len(selected_users)} test users")

        # Bulk-generate JWTs server-side (no login/bcrypt needed)
        print(f"Generating tokens for {len(selected_users)} users...")
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.base_url}/api/testing/tokens",
                json={"count": self.num_voters},
                headers=self._headers(),
            ) as resp:
                token_data = await resp.json()
                if not token_data.get("success"):
                    print(f"ERROR: Could not generate tokens: {token_data}")
                    sys.exit(1)

                self.users = [
                    {"email": t["email"], "token": t["token"]}
                    for t in token_data["data"]["tokens"]
                ]
                print(f"Ready: {len(self.users)} users with tokens")

    async def _login_user(self, session: aiohttp.ClientSession, email: str) -> dict:
        """Login a test user and return their token."""
        async with session.post(
            f"{self.base_url}/api/auth/login",
            json={"email": email, "password": TEST_PASSWORD},
        ) as resp:
            login_data = await resp.json()
            if not login_data.get("success"):
                raise Exception(f"Login failed for {email}: {login_data}")

        return {
            "email": email,
            "token": login_data["data"]["access_token"],
        }

    async def clear_poll_dedup(self):
        """Clear Redis dedup set for this poll so users can vote again.

        This allows re-running the load test on the same poll without
        getting 409 duplicates from previous runs.
        """
        # We use a direct Redis command via a special testing endpoint
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.base_url}/api/testing/reset-poll/{self.poll_id}",
                headers=self._headers(),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    print(f"Cleared previous votes for this poll ({data.get('data', {}).get('cleared', '?')} entries)")
                else:
                    print(f"Warning: Could not clear poll dedup (poll may have leftover votes)")

    async def run(self):
        """Execute the load test."""
        # Clear previous votes so we don't get duplicate errors
        await self.clear_poll_dedup()

        print(f"\nStarting load test for {self.duration} seconds...\n")
        self.start_time = time.time()
        end_time = self.start_time + self.duration

        # Use a semaphore to limit concurrency
        sem = asyncio.Semaphore(self.concurrency)

        async with aiohttp.ClientSession() as session:
            tasks = []
            user_index = 0

            while time.time() < end_time and user_index < len(self.users):
                user = self.users[user_index]
                task = asyncio.create_task(self._cast_vote(session, user, sem))
                tasks.append(task)
                user_index += 1

                # Print progress every 100 votes
                if user_index % 100 == 0:
                    self._print_progress()

            # Wait for all in-flight requests
            await asyncio.gather(*tasks, return_exceptions=True)

        self._print_final_report()

    async def _cast_vote(self, session: aiohttp.ClientSession, user: dict, sem: asyncio.Semaphore):
        """Cast a single vote with rate-limit bypass header."""
        async with sem:
            option_id = random.choice(self.option_ids)
            headers = {
                "Authorization": f"Bearer {user['token']}",
                "X-Load-Test": LOAD_TEST_SECRET,
            }

            start = time.time()
            try:
                async with session.post(
                    f"{self.base_url}/api/polls/{self.poll_id}/vote",
                    json={"option_id": option_id},
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    latency = (time.time() - start) * 1000  # ms
                    self.latencies.append(latency)
                    self.sent += 1

                    if resp.status == 201:
                        self.success += 1
                    elif resp.status == 409:
                        self.duplicates += 1
                    else:
                        self.errors += 1
                        body = await resp.text()
                        key = f"{resp.status}: {body[:100]}"
                        self.error_details[key] = self.error_details.get(key, 0) + 1
            except Exception as e:
                self.errors += 1
                self.sent += 1
                key = f"Connection: {type(e).__name__}"
                self.error_details[key] = self.error_details.get(key, 0) + 1

    def _print_progress(self):
        """Print live progress line."""
        elapsed = time.time() - self.start_time
        rps = self.sent / elapsed if elapsed > 0 else 0
        avg_lat = sum(self.latencies) / len(self.latencies) if self.latencies else 0
        print(
            f"\r  Sent: {self.sent:,} | OK: {self.success:,} | Dup: {self.duplicates:,} | "
            f"Err: {self.errors:,} | RPS: {rps:,.0f} | Avg: {avg_lat:.0f}ms",
            end="",
            flush=True,
        )

    def _print_final_report(self):
        """Print final performance report."""
        elapsed = time.time() - self.start_time
        rps = self.sent / elapsed if elapsed > 0 else 0
        avg_lat = sum(self.latencies) / len(self.latencies) if self.latencies else 0
        p95_lat = sorted(self.latencies)[int(len(self.latencies) * 0.95)] if self.latencies else 0
        p99_lat = sorted(self.latencies)[int(len(self.latencies) * 0.99)] if self.latencies else 0

        print(f"\n\n{'='*60}")
        print(f"LOAD TEST RESULTS")
        print(f"{'='*60}")
        print(f"Duration:     {elapsed:.1f}s")
        print(f"Total Sent:   {self.sent:,}")
        print(f"Successful:   {self.success:,}")
        print(f"Duplicates:   {self.duplicates:,}")
        print(f"Errors:       {self.errors:,}")
        print(f"Success Rate: {((self.success + self.duplicates) / max(self.sent, 1) * 100):.1f}%")
        print(f"RPS:          {rps:,.0f}")
        print(f"Avg Latency:  {avg_lat:.1f}ms")
        print(f"P95 Latency:  {p95_lat:.1f}ms")
        print(f"P99 Latency:  {p99_lat:.1f}ms")
        if self.error_details:
            print(f"\nError Breakdown:")
            for detail, count in sorted(self.error_details.items(), key=lambda x: -x[1]):
                print(f"  [{count:,}x] {detail}")
        print(f"{'='*60}\n")


async def cleanup(base_url: str):
    """Delete all test users from the database."""
    print("Deleting all test users...")
    async with aiohttp.ClientSession() as session:
        async with session.delete(
            f"{base_url}/api/testing/users",
            headers={"X-Load-Test": LOAD_TEST_SECRET},
        ) as resp:
            data = await resp.json()
            if data.get("success"):
                print(f"Deleted {data['data']['deleted']} test users")
            else:
                print(f"Failed to delete: {data}")


async def main():
    parser = argparse.ArgumentParser(description="VoteStream Load Tester")
    parser.add_argument("--url", default="http://127.0.0.1:5000", help="Base URL of the API")
    parser.add_argument("--poll-id", required=False, help="Poll ID to vote on")
    parser.add_argument("--voters", type=int, default=100, help="Number of voters to simulate")
    parser.add_argument("--duration", type=int, default=30, help="Test duration in seconds")
    parser.add_argument("--concurrency", type=int, default=200, help="Max concurrent requests (semaphore)")
    parser.add_argument("--cleanup", action="store_true", help="Delete all test users and exit")

    args = parser.parse_args()

    if args.cleanup:
        await cleanup(args.url)
        return

    if not args.poll_id:
        parser.error("--poll-id is required when running a load test")

    tester = LoadTester(
        base_url=args.url,
        poll_id=args.poll_id,
        num_voters=args.voters,
        duration=args.duration,
        concurrency=args.concurrency,
    )

    await tester.setup()
    await tester.run()


if __name__ == "__main__":
    asyncio.run(main())
