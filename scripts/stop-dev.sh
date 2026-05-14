#!/usr/bin/env bash
# Stop all AccountManagement dev services (backend + frontend)

BACKEND_PORT=8000
FRONTEND_PORT=1420

stopped=0

for PORT in $BACKEND_PORT $FRONTEND_PORT; do
  PIDS=$(lsof -ti tcp:$PORT 2>/dev/null)
  if [ -n "$PIDS" ]; then
    echo "Stopping process(es) on port $PORT: $PIDS"
    kill $PIDS 2>/dev/null
    stopped=$((stopped + 1))
  fi
done

if [ $stopped -eq 0 ]; then
  echo "No dev services running."
else
  echo "Done. Stopped $stopped service(s)."
fi
