"""SSE stream API route — real-time vote results via Server-Sent Events."""

import structlog
from flask import Blueprint, Response

from app.services import stream_service

logger = structlog.get_logger(__name__)

stream_bp = Blueprint("stream", __name__, url_prefix="/api/polls")


@stream_bp.route("/<poll_id>/stream", methods=["GET"])
def stream_results(poll_id: str):
    """SSE endpoint for streaming live vote results.

    Clients connect to this endpoint and receive real-time updates
    whenever a vote is cast. The connection stays open until the
    client disconnects.

    Response headers:
    - Content-Type: text/event-stream
    - Cache-Control: no-cache (prevent caching of stream)
    - X-Accel-Buffering: no (prevent nginx buffering)
    """
    try:
        logger.info("stream.stream_results.connected", poll_id=poll_id)
        return Response(
            stream_service.stream_results(poll_id),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    except Exception as unexpected_error:
        logger.error("stream.stream_results.failed",
                     error=str(unexpected_error), poll_id=poll_id)
        return {"success": False, "data": None, "error": "Stream initialization failed"}, 500
