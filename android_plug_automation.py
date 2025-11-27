#!/usr/bin/env python3
import os
import time
import threading
import requests
import tinytuya


class PlugController:
    def __init__(
        self,
        name: str,
        prometheus_url: str,
        plug_id: str,
        plug_ip: str,
        plug_key: str,
        check_interval: int,
        max_charge: float,
        min_charge: float,
        protocol_version: float,
    ):
        """
        name: device name like 'pixel2' or 'pixel3a'
        """
        self.name = name
        self.prometheus_url = prometheus_url.rstrip("/")
        self.check_interval = check_interval
        self.max_charge = max_charge
        self.min_charge = min_charge

        self.metric_prefix = f"{self.name}_android"
        self.metric_battery_level = f"{self.metric_prefix}_battery_level_percent"
        self.metric_ac_powered = f"{self.metric_prefix}_battery_ac_powered"
        self.metric_usb_powered = f"{self.metric_prefix}_battery_usb_powered"

        self.plug = tinytuya.OutletDevice(plug_id, plug_ip, plug_key)
        self.plug.set_version(protocol_version)

    def prometheus_query(self, metric_name: str):
        try:
            r = requests.get(
                f"{self.prometheus_url}/api/v1/query",
                params={"query": metric_name},
                timeout=5,
            )
            r.raise_for_status()
            result = r.json()["data"]["result"]
            if result:
                return float(result[0]["value"][1])
            return None
        except Exception as e:
            print(f"[{self.name}] [ERROR] Prometheus query failed for {metric_name}: {e}")
            return None

    def loop(self):
        while True:
            percent = self.prometheus_query(self.metric_battery_level)
            ac_powered = self.prometheus_query(self.metric_ac_powered)
            usb_powered = self.prometheus_query(self.metric_usb_powered)

            if percent is None or (ac_powered is None and usb_powered is None):
                print(f"[{self.name}] [WARN] Missing metrics.")
                time.sleep(self.check_interval)
                continue

            charging = ac_powered == 1.0 or usb_powered == 1.0

            print(f"[{self.name}] [INFO] Battery: {percent}%, Charging: {charging}")

            if percent >= self.max_charge and charging:
                print(f"[{self.name}] [ACTION] Battery full → Turning OFF plug")
                self.plug.set_status(False, 1)
            elif percent <= self.min_charge and not charging:
                print(f"[{self.name}] [ACTION] Battery low → Turning ON plug")
                self.plug.set_status(True, 1)
            else:
                print(f"[{self.name}] [STATE] No action needed.")

            time.sleep(self.check_interval)


def load_devices_from_env():
    devices_str = os.environ["DEVICES"]
    devices = [d.strip() for d in devices_str.split(",") if d.strip()]
    if not devices:
        raise RuntimeError("DEVICES is empty – configure at least one device in .env")
    return devices


def build_plug_config(name: str, prometheus_url: str):
    prefix = name.upper()
    plug_id = os.environ[f"{prefix}_PLUG_ID"]
    plug_ip = os.environ[f"{prefix}_PLUG_IP"]
    plug_key = os.environ[f"{prefix}_PLUG_KEY"]
    check_interval = int(os.getenv(f"{prefix}_CHECK_INTERVAL", "120"))
    max_charge = float(os.getenv(f"{prefix}_MAX_CHARGE", "80"))
    min_charge = float(os.getenv(f"{prefix}_MIN_CHARGE", "20"))
    protocol_version = float(os.getenv(f"{prefix}_PLUG_PROTOCOL_VERSION", "3.4"))

    return {
        "name": name,
        "plug_id": plug_id,
        "plug_ip": plug_ip,
        "plug_key": plug_key,
        "check_interval": check_interval,
        "max_charge": max_charge,
        "min_charge": min_charge,
        "protocol_version": protocol_version,
        "prometheus_url": prometheus_url,
    }


def main():
    prometheus_url = os.environ["PROMETHEUS_URL"]
    devices = load_devices_from_env()
    print(f"[INFO] Plug controllers for devices: {devices}")

    for dev in devices:
        cfg = build_plug_config(dev, prometheus_url)
        controller = PlugController(
            name=cfg["name"],
            prometheus_url=cfg["prometheus_url"],
            plug_id=cfg["plug_id"],
            plug_ip=cfg["plug_ip"],
            plug_key=cfg["plug_key"],
            check_interval=cfg["check_interval"],
            max_charge=cfg["max_charge"],
            min_charge=cfg["min_charge"],
            protocol_version=cfg["protocol_version"],
        )
        t = threading.Thread(target=controller.loop, daemon=True)
        t.start()

    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
