"""
BloodConnect Microservices Local Orchestrator
Starts the API Gateway and all 8 microservices concurrently with health monitoring
and graceful shutdown.

Usage:
  python run_microservices.py          # Starts all services and keeps running
  python run_microservices.py --test   # Starts services, tests health, and exits
"""

import sys
import os
import time
import signal
import subprocess
from typing import Dict, List, Optional
import urllib.request
import json

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SERVICES_CONFIG = [
    {"name": "auth-service", "port": 5001, "dir": os.path.join(BASE_DIR, "services", "auth-service")},
    {"name": "user-service", "port": 5002, "dir": os.path.join(BASE_DIR, "services", "user-service")},
    {"name": "inventory-service", "port": 5003, "dir": os.path.join(BASE_DIR, "services", "inventory-service")},
    {"name": "emergency-service", "port": 5004, "dir": os.path.join(BASE_DIR, "services", "emergency-service")},
    {"name": "history-service", "port": 5005, "dir": os.path.join(BASE_DIR, "services", "history-service")},
    {"name": "notification-service", "port": 5006, "dir": os.path.join(BASE_DIR, "services", "notification-service")},
    {"name": "analytics-service", "port": 5007, "dir": os.path.join(BASE_DIR, "services", "analytics-service")},
    {"name": "audit-service", "port": 5008, "dir": os.path.join(BASE_DIR, "services", "audit-service")},
    {"name": "api-gateway", "port": 5000, "dir": os.path.join(BASE_DIR, "api-gateway")},
]


class MicroservicesOrchestrator:
    def __init__(self):
        self.processes: Dict[str, subprocess.Popen] = {}
        self.is_shutting_down = False

    def start_service(self, config: dict) -> subprocess.Popen:
        """Launches an individual microservice as a child process."""
        name = config["name"]
        port = config["port"]
        service_dir = config["dir"]

        env = os.environ.copy()
        env["PYTHONPATH"] = f"{BASE_DIR};{service_dir};" + env.get("PYTHONPATH", "")

        cmd = [sys.executable, os.path.join(service_dir, "app.py")]
        proc = subprocess.Popen(
            cmd,
            cwd=service_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self.processes[name] = proc
        return proc

    def start_all(self):
        """Starts all microservices and API Gateway in order."""
        print("=" * 70)
        print(" BloodConnect — Microservices Architecture Startup")
        print("=" * 70)

        for cfg in SERVICES_CONFIG:
            name = cfg["name"]
            port = cfg["port"]
            print(f"[*] Starting {name:<22} on port {port}...", end="", flush=True)
            self.start_service(cfg)
            print(" [PID: {}]".format(self.processes[name].pid))

        print("\nWaiting for services to finish initializing...")
        time.sleep(4)

    def check_health(self) -> Dict[str, bool]:
        """Polls health endpoints for each running service with retry."""
        statuses = {}
        for cfg in SERVICES_CONFIG:
            name = cfg["name"]
            port = cfg["port"]
            url = f"http://127.0.0.1:{port}/health"
            is_ok = False
            for _ in range(3):
                try:
                    with urllib.request.urlopen(url, timeout=2.0) as resp:
                        if resp.getcode() == 200:
                            is_ok = True
                            break
                except Exception:
                    time.sleep(0.5)
            statuses[name] = is_ok
        return statuses

    def print_status_table(self):
        """Displays an executive status table of all services."""
        statuses = self.check_health()
        print("\n" + "=" * 70)
        print(f" {'Service':<22} | {'Port':<6} | {'Health Check URL':<28} | Status")
        print("-" * 70)
        for cfg in SERVICES_CONFIG:
            name = cfg["name"]
            port = cfg["port"]
            url = f"http://127.0.0.1:{port}/health"
            is_ok = statuses.get(name, False)
            status_text = "ONLINE" if is_ok else "OFFLINE"
            print(f" {name:<22} | {port:<6} | {url:<28} | {status_text}")
        print("=" * 70)

        gateway_ok = statuses.get("api-gateway", False)
        if gateway_ok:
            print("\n>> Web Application available at: http://127.0.0.1:5000")
            print(">> Aggregate Ecosystem Health: http://127.0.0.1:5000/health/all")
            print(">> Press Ctrl+C at any time to shut down all services gracefully.\n")
        else:
            print("\n[!] WARNING: API Gateway is not responding. Check logs above.\n")

    def shutdown(self):
        """Terminates all running child service processes."""
        if self.is_shutting_down:
            return
        self.is_shutting_down = True
        print("\n[*] Gracefully stopping all microservices...")
        for name, proc in self.processes.items():
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except Exception:
                    proc.kill()
        print("[✓] All services stopped.")


def main():
    orchestrator = MicroservicesOrchestrator()

    def sig_handler(sig, frame):
        orchestrator.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)

    try:
        orchestrator.start_all()
        orchestrator.print_status_table()

        if "--test" in sys.argv:
            statuses = orchestrator.check_health()
            all_ok = all(statuses.values())
            orchestrator.shutdown()
            if all_ok:
                print("\n[✓] ALL MICROSERVICES PASSED HEALTH VERIFICATION!")
                sys.exit(0)
            else:
                failed = [k for k, v in statuses.items() if not v]
                print(f"\n[!] Failed health checks: {failed}")
                sys.exit(1)

        # Keep running and monitor processes
        while True:
            time.sleep(2)
            for name, proc in list(orchestrator.processes.items()):
                if proc.poll() is not None:
                    out, _ = proc.communicate()
                    print(f"\n[!] Warning: Service '{name}' exited unexpectedly with code {proc.returncode}.")
                    if out:
                        print(f"--- {name} output ---\n{out[:500]}\n---")
    except KeyboardInterrupt:
        orchestrator.shutdown()
    except Exception as e:
        print(f"Error during execution: {e}")
        orchestrator.shutdown()


if __name__ == "__main__":
    main()
