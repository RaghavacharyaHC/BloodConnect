"""
Automated Process and Syntax Test for BloodConnect Microservices
Verifies that all 8 microservices and the API Gateway compile, import, and initialize cleanly.
"""

import sys
import os
import subprocess
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVICES = [
    ("auth-service", 5001),
    ("user-service", 5002),
    ("inventory-service", 5003),
    ("emergency-service", 5004),
    ("history-service", 5005),
    ("notification-service", 5006),
    ("analytics-service", 5007),
    ("audit-service", 5008),
]


class MicroservicesImportTestCase(unittest.TestCase):
    def test_api_gateway_import(self):
        """Verifies API Gateway application imports cleanly."""
        code = f"""
import sys
sys.path.insert(0, r"{BASE_DIR}")
sys.path.insert(0, r"{os.path.join(BASE_DIR, 'api-gateway')}")
import app
assert app.app is not None
print("API Gateway Imported Successfully")
"""
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"API Gateway failed to import:\n{res.stderr}")

    def test_all_services_import_cleanly(self):
        """Verifies each microservice application imports in an independent process."""
        for s_name, port in SERVICES:
            s_dir = os.path.join(BASE_DIR, "services", s_name)
            code = f"""
import sys
sys.path.insert(0, r"{BASE_DIR}")
sys.path.insert(0, r"{s_dir}")
import app
assert app.app is not None
print("{s_name}: OK")
"""
            res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Service {s_name} failed to import:\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
