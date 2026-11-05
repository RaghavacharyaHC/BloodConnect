"""
BloodConnect Analytics Microservice Entrypoint
Port: 5007
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask
from models.db import init_analytics_db
from routes.analytics_routes import analytics_bp
from shared.configuration.config import get_secret_key, DEFAULT_PORTS

app = Flask(__name__)
app.secret_key = get_secret_key()

app.register_blueprint(analytics_bp, url_prefix="/api/analytics")
init_analytics_db()


@app.route("/health")
def root_health():
    from routes.analytics_routes import health
    return health()


if __name__ == "__main__":
    port = int(os.environ.get("ANALYTICS_SERVICE_PORT", DEFAULT_PORTS["analytics"]))
    app.run(host="0.0.0.0", port=port, debug=False)
