#!/bin/bash
# Публичный HTTPS-адрес для мини-приложения (cloudflared).
# Адрес стабилен, пока живёт процесс, — в отличие от бесплатного
# localhost.run, который рвёт соединение по простоу и ротирует домен.
cd "$(dirname "$0")" || exit 1

PORT=8782
LOG=/tmp/transport_cf.log
URL_FILE=/tmp/transport_tunnel_url

pkill -f "cloudflared tunnel" 2>/dev/null
pkill -f "nokey@localhost.run" 2>/dev/null
pkill -f "transport_heartbeat" 2>/dev/null
sleep 1
rm -f "$LOG"

echo "Поднимаю туннель (cloudflared)…"
nohup "$HOME/tools/cloudflared" tunnel --no-autoupdate --url "http://127.0.0.1:${PORT}" \
  > "$LOG" 2>&1 &

URL=""
for _ in $(seq 1 60); do
  URL=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG" | head -1)
  [ -n "$URL" ] && break
  sleep 1
done

if [ -z "$URL" ]; then
  echo "Не удалось получить адрес туннеля. Смотри $LOG"
  exit 1
fi

echo "$URL" > "$URL_FILE"
echo "Публичный адрес: $URL"

# Пинг: туннель не должен простаивать
cat > /tmp/transport_heartbeat.sh <<HEARTBEAT
#!/bin/bash
URL_FILE=$URL_FILE
while pgrep -f "cloudflared tunnel" >/dev/null 2>&1; do
  URL=\$(cat "\$URL_FILE" 2>/dev/null)
  [ -n "\$URL" ] && curl -fsS --max-time 20 "\$URL/api/bot" >/dev/null 2>&1
  sleep 120
done
HEARTBEAT
chmod +x /tmp/transport_heartbeat.sh
nohup /tmp/transport_heartbeat.sh > /tmp/transport_heartbeat.log 2>&1 &

# Прописываем адрес в .bot.env
if [ -f .bot.env ]; then
  grep -v '^TG_WEBAPP_URL=' .bot.env > .bot.env.tmp
  mv .bot.env.tmp .bot.env
else
  : > .bot.env
fi
echo "TG_WEBAPP_URL=${URL}/mini" >> .bot.env
chmod 600 .bot.env

# Режим для сторожа: только туннель, приложение не трогаем
if [ "$1" = "--daemon" ]; then
  echo "Туннель поднят: ${URL}/mini"
  exit 0
fi

# Перезапускаем приложение — бот заново ставит кнопку и меню
echo "Перезапускаю приложение…"
pkill -f "app.py --no-browser --port ${PORT}" 2>/dev/null
sleep 2
for PY in "./.venv/bin/python" "/opt/anaconda3/bin/python" \
         "/opt/anaconda3/bin/python" "python3"; do
  if "$PY" -c "import telethon" >/dev/null 2>&1; then
    nohup "$PY" app.py --no-browser --port ${PORT} >> /tmp/transport_app.log 2>&1 &
    break
  fi
done

sleep 5
echo "Мини-приложение: ${URL}/mini"
echo "Бот: @$(curl -s http://127.0.0.1:${PORT}/api/bot | sed -n 's/.*"username": *"\([^"]*\)".*/\1/p')"
