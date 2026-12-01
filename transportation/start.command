#!/bin/bash
cd "$(dirname "$0")" || exit 1

# Если приложение уже запущено — просто откроем его в браузере.
if curl -fsS --max-time 2 http://127.0.0.1:8782/ >/dev/null 2>&1; then
  open "http://127.0.0.1:8782/"
  exit 0
fi

for PY in "./.venv/bin/python" "/opt/anaconda3/bin/python" "python3"; do
  if "$PY" -c "import telethon" >/dev/null 2>&1; then
    exec "$PY" app.py --port 8782
  fi
done
echo "Не найден Python с telethon."
read -r -n 1
