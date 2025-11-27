#!/usr/bin/env python3
import os
import time
import subprocess
import threading
from prometheus_client import Gauge, start_http_server, CollectorRegistry


class AndroidDeviceExporter:
    def __init__(self, name: str, adb_ip: str, scrape_interval: int, connect_retries: int, registry: CollectorRegistry):
        """
        name: logical device name like 'pixel2' or 'pixel3a'
        """
        self.name = name
        self.adb_ip = adb_ip
        self.scrape_interval = scrape_interval
        self.connect_retries = connect_retries
        self.registry = registry

        prefix = f"{self.name}_android"

        # Metrics – same as before, but prefixed per device
        self.battery_level = Gauge(
            f"{prefix}_battery_level_percent",
            "Battery level in percent",
            registry=registry,
        )
        self.battery_voltage = Gauge(
            f"{prefix}_battery_voltage_mv",
            "Battery voltage in millivolts",
            registry=registry,
        )
        self.battery_temperature = Gauge(
            f"{prefix}_battery_temperature_decicelsius",
            "Battery temperature in deci-Celsius",
            registry=registry,
        )
        self.battery_usb_powered = Gauge(
            f"{prefix}_battery_usb_powered",
            "Is USB powering the device (1=true, 0=false)",
            registry=registry,
        )
        self.battery_ac_powered = Gauge(
            f"{prefix}_battery_ac_powered",
            "Is AC powering the device (1=true, 0=false)",
            registry=registry,
        )
        self.storage_total = Gauge(
            f"{prefix}_storage_total_bytes",
            "Total storage in bytes",
            registry=registry,
        )
        self.storage_available = Gauge(
            f"{prefix}_storage_available_bytes",
            "Available storage in bytes",
            registry=registry,
        )

    def adb_run(self, command_args):
        full_command = ["adb", "-s", self.adb_ip] + command_args
        result = subprocess.run(full_command, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"ADB command failed: {' '.join(full_command)}\nError: {result.stderr.strip()}"
            )
        return result.stdout

    def connect_device(self):
        print(f"[{self.name}] Connecting to {self.adb_ip}...")
        result = subprocess.run(["adb", "connect", self.adb_ip], capture_output=True, text=True)
        print(result.stdout.strip())

    def ensure_connected(self):
        for attempt in range(self.connect_retries):
            try:
                devices = subprocess.run(["adb", "devices"], capture_output=True, text=True).stdout
                if self.adb_ip in devices and "device" in devices:
                    return True
                self.connect_device()
                time.sleep(2)
            except Exception as e:
                print(f"[{self.name}] Error checking device connection: {e}")
                time.sleep(2)
        raise RuntimeError(f"[{self.name}] Could not connect to device {self.adb_ip}")

    def get_battery_info(self):
        output = self.adb_run(["shell", "dumpsys", "battery"])
        print(f"[{self.name}] BATTERY RAW OUTPUT:\n{output}")
        lines = output.splitlines()
        data = {}
        for line in lines:
            parts = line.strip().split(": ")
            if len(parts) == 2:
                key, val = parts
                data[key.strip()] = val.strip()
        return data

    def get_storage_info(self):
        output = self.adb_run(["shell", "df", "/data"])
        print(f"[{self.name}] STORAGE RAW OUTPUT:\n{output}")
        lines = output.splitlines()
        if len(lines) >= 2:
            parts = lines[1].split()
            if len(parts) >= 4:
                total = parts[1]
                available = parts[3]
                return self.parse_size(total), self.parse_size(available)
        return None, None

    @staticmethod
    def parse_size(size_str):
        """Parse sizes like '5.8G' into bytes."""
        units = {"K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}
        if not size_str:
            return 0.0
        last = size_str[-1]
        if last in units:
            return float(size_str[:-1]) * units[last]
        else:
            return float(size_str)

    def loop(self):
        while True:
            try:
                self.ensure_connected()

                battery = self.get_battery_info()
                self.battery_level.set(float(battery.get("level", 0)))
                self.battery_voltage.set(float(battery.get("voltage", 0)))
                self.battery_temperature.set(float(battery.get("temperature", 0)))

                usb_powered = 1 if battery.get("USB powered", "false") == "true" else 0
                ac_powered = 1 if battery.get("AC powered", "false") == "true" else 0
                self.battery_usb_powered.set(usb_powered)
                self.battery_ac_powered.set(ac_powered)

                total, available = self.get_storage_info()
                if total is not None and available is not None:
                    self.storage_total.set(total)
                    self.storage_available.set(available)

                print(f"[{self.name}] ✅ Metrics updated successfully.")
            except Exception as e:
                print(f"[{self.name}] ❌ Error updating metrics: {e}")

            time.sleep(self.scrape_interval)


def load_devices_from_env():
    devices_str = os.environ["DEVICES"]  # e.g. "pixel2,pixel3a"
    devices = [d.strip() for d in devices_str.split(",") if d.strip()]
    if not devices:
        raise RuntimeError("DEVICES is empty – configure at least one device in .env")
    return devices


def build_device_config(name: str):
    """
    name: 'pixel2' -> env prefix 'PIXEL2'
    """
    prefix = name.upper()
    adb_ip = os.environ[f"{prefix}_ADB_IP"]
    scrape_interval = int(os.getenv(f"{prefix}_SCRAPE_INTERVAL", "180"))
    connect_retries = int(os.getenv(f"{prefix}_ADB_CONNECT_RETRIES", "3"))
    exporter_port = int(os.environ[f"{prefix}_EXPORTER_PORT"])
    return {
        "name": name,
        "adb_ip": adb_ip,
        "scrape_interval": scrape_interval,
        "connect_retries": connect_retries,
        "exporter_port": exporter_port,
    }


def main():
    devices = load_devices_from_env()
    print(f"[INFO] Devices configured: {devices}")

    # One HTTP server per device, each with its own registry & port
    for dev in devices:
        cfg = build_device_config(dev)

        registry = CollectorRegistry()
        exporter = AndroidDeviceExporter(
            name=cfg["name"],
            adb_ip=cfg["adb_ip"],
            scrape_interval=cfg["scrape_interval"],
            connect_retries=cfg["connect_retries"],
            registry=registry,
        )

        print(f"[{dev}] 🚀 Starting Prometheus exporter on port {cfg['exporter_port']}...")
        start_http_server(cfg["exporter_port"], registry=registry)

        t = threading.Thread(target=exporter.loop, daemon=True)
        t.start()

    # Keep main thread alive
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
