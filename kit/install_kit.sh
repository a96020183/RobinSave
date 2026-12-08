#!/bin/sh
# Set up the RobinSave kit on Ubuntu 22.04 (ASUS NUC 14 Essential + UGen300). Not yet run on kit hardware.
# Before this: install ASUS's Linux packages for the UGen300 (github.com/Asus-UGen-Series: version-matched `hailort`
# and `hailort-usb-driver` .deb); after this script creates .venv-hailo, install the matching PyHailoRT wheel into it. The stick comes up
# as "UGen300 USB Loader" after every power cycle and that driver package uploads its runtime. Then `hailortcli fw-control
# identify` must report HAILO10H with a firmware HailoRT accepts (else `hailo_rfs_upload fw-update`, see the ASUS guide).
set -e
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev build-essential cmake chromium-browser ffmpeg curl
sudo useradd --create-home --groups plugdev,video,audio robinsave || true
sudo mkdir -p /opt/robinsave && sudo cp -r . /opt/robinsave && sudo chown -R robinsave /opt/robinsave
sudo rm -rf /opt/robinsave/.venv /opt/robinsave/private /opt/robinsave/work /opt/robinsave/*.zip  # Windows env and team files stay off the kit
sudo chmod +x /opt/robinsave/kit/*.sh  # a zip from Windows drops the executable bit
cd /opt/robinsave
sudo -u robinsave python3 -m venv .venv-hailo
# llama-cpp-python ships no Linux wheel on PyPI: take the CPU wheel from its own index, else it builds from source.
sudo -u robinsave .venv-hailo/bin/pip install --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu -r requirements-hailo.txt
# The station appears when the power button is pressed: auto-login, then the kiosk script on the desktop session.
if [ -f /etc/gdm3/custom.conf ]; then
  sudo sed -i 's/^#\?\s*AutomaticLoginEnable.*/AutomaticLoginEnable=true/; s/^#\?\s*AutomaticLogin\s*=.*/AutomaticLogin=robinsave/' /etc/gdm3/custom.conf
  grep -q '^AutomaticLogin=robinsave' /etc/gdm3/custom.conf || printf '[daemon]\nAutomaticLoginEnable=true\nAutomaticLogin=robinsave\n' | sudo tee -a /etc/gdm3/custom.conf >/dev/null
fi
sudo -u robinsave mkdir -p /home/robinsave/.config/autostart
printf '[Desktop Entry]\nType=Application\nName=RobinSave station\nExec=/opt/robinsave/kit/kiosk.sh\nX-GNOME-Autostart-enabled=true\n' | sudo -u robinsave tee /home/robinsave/.config/autostart/robinsave.desktop >/dev/null
# The handset microphone needs the browser's audio-record permission when Chromium is a snap.
if command -v snap >/dev/null && snap list chromium >/dev/null 2>&1; then sudo snap connect chromium:audio-record || true; fi
echo "Now install the HailoRT Python wheel into .venv-hailo, then:"
echo "  sudo -u robinsave .venv-hailo/bin/python tools/prepare_models.py          # CPU spares, camera, Paraformer"
echo "  sudo -u robinsave .venv-hailo/bin/python tools/prepare_hailo_models.py --hailort v<the version hailortcli reports>"
echo "  sudo -u robinsave .venv-hailo/bin/python tools/hailo_day1.py              # day-one numbers"
# The kiosk browser needs the policy file for the handset microphone and autoplay (no prompts on a keyboard-less kit).
for d in /etc/chromium-browser/policies/managed /etc/chromium/policies/managed; do sudo mkdir -p "$d" && sudo cp kit/chromium-policy.json "$d/robinsave.json"; done
# The station runs as a user: the hailort-usb-driver package's udev rule must grant the USB device (ASUS vendor id 0b05)
# to its group; HailoRT's PCIe rule alone is not enough. Check on day one:
# The USB rule (ASUS vendor id), not HailoRT's PCIe one:
if ! grep -rqil "0b05" /etc/udev/rules.d /lib/udev/rules.d 2>/dev/null; then
  echo "WARNING: no udev rule for the UGen300 found; the station may need to run as root"
fi
sudo cp kit/robinsave-station.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable robinsave-station
echo "Reboot: the kit logs in as robinsave and opens the station full-screen on the TV."
