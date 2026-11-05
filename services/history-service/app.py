"""
BloodConnect History Microservice Entrypoint
Port: 5005
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask
from models.db import init_history_db
from routes.history_routes import history_bp
from shared.configuration.config import get_secret_key, DEFAULT_PORTS

app = Flask(__name__)
app.secret_key = get_secret_key()

app.register_blueprint(history_bp, url_prefix="/api/history")
init_history_db()


@app.route("/health")
def root_health():
    from routes.history_routes import health
    return health()


if __name__ == "__main__":
    port = int(os.environ.get("HISTORY_SERVICE_PORT", DEFAULT_PORTS["history"]))
    app.run(host="0.0.0.0", port=port, debug=False)
