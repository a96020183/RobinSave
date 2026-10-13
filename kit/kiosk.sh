#!/bin/sh
# Opens the station full-screen in group mode. Started from the kiosk user's desktop autostart.
# Not yet tested on kit hardware. Microphone permission and autoplay come from chromium-policy.json.
URL="http://127.0.0.1:8873/?group=1"
# Never blank the TV in the middle of a session (X11 and GNOME; harmless where unsupported).
xset s off -dpms 2>/dev/null
gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null
gsettings set org.gnome.desktop.screensaver lock-enabled false 2>/dev/null
# The server answers within seconds (models load in the background), so wait as long as it takes.
until curl -fs -m 2 http://127.0.0.1:8873/api/health >/dev/null; do sleep 1; done
# If the browser ever closes or crashes, bring it straight back.
while true; do
  chromium --kiosk --noerrdialogs --disable-translate --no-first-run \
    --autoplay-policy=no-user-gesture-required "$URL"
  sleep 2
done
