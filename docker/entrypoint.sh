#!/bin/sh
# Says once, at the start, what is missing (index, corpus), then starts the server anyway: /health answers and /ready says 503
# until it is fixed, which is easier to look into than a container that keeps stopping.
python -m rag.readiness || echo "Starting anyway. GET /ready returns 503 until the problems above are fixed." >&2
exec "$@"
