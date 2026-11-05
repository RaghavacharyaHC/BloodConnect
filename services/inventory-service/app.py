"""
BloodConnect Inventory Microservice Entrypoint
Port: 5003
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask
from models.db import init_inventory_db, seed_sample_inventory
from routes.inventory_routes import inventory_bp
from shared.configuration.config import get_secret_key, DEFAULT_PORTS

app = Flask(__name__)
app.secret_key = get_secret_key()

app.register_blueprint(inventory_bp, url_prefix="/api/inventory")
init_inventory_db()
seed_sample_inventory()


@app.route("/health")
def root_health():
    from routes.inventory_routes import health
    return health()


if __name__ == "__main__":
    port = int(os.environ.get("INVENTORY_SERVICE_PORT", DEFAULT_PORTS["inventory"]))
    app.run(host="0.0.0.0", port=port, debug=False)
