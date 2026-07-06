"""Background flush worker — batch-writes vote records from Redis to PostgreSQL."""

import json
import threading
import time

import structlog

from app.core.redis_client import get_redis
from app.core.database import get_session
from app.models.vote import Vote

logger = structlog.get_logger(__name__)


class FlushWorker:
    """Background thread that periodically flushes buffered votes from Redis to PostgreSQL.

    Vote records are buffered in Redis lists (one per poll) to decouple vote
    throughput from database write capacity. This worker reads from those lists
    and performs bulk inserts into PostgreSQL at a configurable interval.

    Usage:
        worker = FlushWorker(interval_seconds=5)
        worker.start()  # runs in a daemon thread
        # ... later ...
        worker.stop()
    """

    def __init__(self, interval_seconds: int = 5):
        self.interval = interval_seconds
        self._stop_event = threading.Event()
        self._thread = None

    def start(self):
        """Start the flush worker in a daemon thread."""
        try:
            self._thread = threading.Thread(target=self._run, daemon=True, name="flush-worker")
            self._thread.start()
            logger.info("flush_worker.start.success", interval=self.interval)
        except Exception as unexpected_error:
            logger.error("flush_worker.start.failed", error=str(unexpected_error))

    def stop(self):
        """Signal the worker to stop."""
        try:
            self._stop_event.set()
            if self._thread:
                self._thread.join(timeout=10)
            logger.info("flush_worker.stop.success")
        except Exception as unexpected_error:
            logger.error("flush_worker.stop.failed", error=str(unexpected_error))

    def _run(self):
        """Main loop: sleep, then flush all poll buffers."""
        while not self._stop_event.is_set():
            try:
                self._flush_all_buffers()
            except Exception as unexpected_error:
                logger.exception("flush_worker._run.error",
                                 error=str(unexpected_error))
            self._stop_event.wait(self.interval)

    def _flush_all_buffers(self):
        """Find all poll buffer keys and flush them."""
        try:
            redis = get_redis()

            # Find all active buffer keys
            buffer_key_list = list(redis.scan_iter(match="poll:*:buffer"))

            for buffer_key in buffer_key_list:
                self._flush_buffer(redis, buffer_key)

            if buffer_key_list:
                logger.info("flush_worker._flush_all_buffers.success",
                            buffer_count=len(buffer_key_list))
        except Exception as unexpected_error:
            logger.error("flush_worker._flush_all_buffers.failed",
                         error=str(unexpected_error))

    def _flush_buffer(self, redis, buffer_key: str):
        """Flush a single poll's vote buffer to PostgreSQL.

        Uses LPOP in a loop to drain the buffer. Each record is parsed
        and inserted as a Vote row. Duplicate votes (from race conditions)
        are silently skipped via the unique constraint.

        Args:
            redis: Redis client instance
            buffer_key: The Redis key for the vote buffer
        """
        try:
            vote_record_list = []
            max_batch_size = 500  # Max records per DB transaction

            while True:
                raw_record = redis.lpop(buffer_key)
                if raw_record is None:
                    break
                try:
                    vote_record_dict = json.loads(raw_record)
                    vote_record_list.append(vote_record_dict)
                except json.JSONDecodeError:
                    logger.warning("flush_worker._flush_buffer.invalid_record",
                                   buffer_key=buffer_key, record=raw_record)
                    continue

                if len(vote_record_list) >= max_batch_size:
                    self._insert_batch(vote_record_list)
                    vote_record_list = []

            if vote_record_list:
                self._insert_batch(vote_record_list)
        except Exception as unexpected_error:
            logger.error("flush_worker._flush_buffer.failed",
                         error=str(unexpected_error), buffer_key=buffer_key)

    def _insert_batch(self, vote_record_list: list[dict]):
        """Insert a batch of vote records into PostgreSQL.

        Skips duplicates silently (the unique constraint on poll_id + user_id
        will reject them). This is expected behavior since Redis dedup and
        DB constraints provide defense-in-depth.

        Args:
            vote_record_list: List of vote record dicts to insert
        """
        try:
            inserted_count = 0
            skipped_count = 0

            with get_session() as session:
                for vote_record_dict in vote_record_list:
                    try:
                        vote = Vote(
                            poll_id=vote_record_dict["poll_id"],
                            option_id=vote_record_dict["option_id"],
                            user_id=vote_record_dict["user_id"],
                        )
                        session.add(vote)
                        session.flush()
                        inserted_count += 1
                    except Exception:
                        session.rollback()
                        skipped_count += 1

                session.commit()

            if inserted_count > 0:
                logger.info("flush_worker._insert_batch.success",
                            inserted_count=inserted_count, skipped_count=skipped_count)
        except Exception as unexpected_error:
            logger.error("flush_worker._insert_batch.failed",
                         error=str(unexpected_error),
                         batch_size=len(vote_record_list))
