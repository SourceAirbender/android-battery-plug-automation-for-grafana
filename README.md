# android-battery-plug-automation-for-grafana
gather and serve battery & storage metrics from android phones (via ADB) to prometheus
and automatically control w/ smart plugs (tuya / tinytuya compatible only).
Idea is to keep phones within 20%-80%, and visualize on Grafana Dashboard.

![Example Grafana dashboard with Pixel2 Metrics](img/pixel2_example_grafana.png)

![Example Grafana dashboard with Pixel3a Metrics](img/pixel3a_example_grafana.png)

## Features
- Multiple Android devices, configured via .env
- prometheus exporters show these metrics per device:
  - Battery level, voltage, temperature
  - AC / USB power state
  - Storage total / free
- automatic charging control:
  - plug off when battery >= MAX_CHARGE
  - plug on when battery <= MIN_CHARGE
- uses tuya local control (via `tinytuya`) – no cloud (still requires tuya dev account to grab the plug ID and key and such unless you have so other method of getting that information)
- `install.sh` / `uninstall.sh` with:
  - virtualenv setup
  - dependency installation
  - environment validation
  - IP ping checks
  - systemd unit generation

requires adb installed and working (Android Platform Tools) and compatible tuya plug.
