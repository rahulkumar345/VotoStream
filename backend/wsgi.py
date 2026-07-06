"""WSGI entrypoint — uses Waitress as the production server.

Waitress is a production-quality, pure-Python WSGI server that works
on both Windows and Linux (unlike Gunicorn which is Linux-only).

Usage:
    Development:  python wsgi.py          (Flask dev server, port 5000)
    Production:   waitress-serve --port=5000 wsgi:app
"""

from app import create_app

app = create_app()

if __name__ == "__main__":
    import os

    is_dev = os.getenv("FLASK_ENV", "development") == "development"

    if is_dev:
        # Flask dev server with hot reloading
        app.run(debug=True, threaded=True, port=5000)
    else:
        # Production: Waitress (multi-threaded, no GIL-release needed)
        # NOTE: SSE endpoints block 1 thread per connected client, so
        # thread count must be much higher than expected concurrent users.
        from waitress import serve

        thread_count = int(os.getenv("WAITRESS_THREADS", "50"))
        print(f"Starting Waitress production server on http://0.0.0.0:5000 ({thread_count} threads)")
        serve(app, host="0.0.0.0", port=5000, threads=thread_count)
