"""
BloodConnect Auth Microservice Entrypoint
Port: 5001
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask
from models.db import init_auth_db, seed_default_admin
from routes.auth_routes import auth_bp, health
from shared.configuration.config import get_secret_key, DEFAULT_PORTS

app = Flask(__name__)
app.secret_key = get_secret_key()

# Register routes with /api/auth prefix
app.register_blueprint(auth_bp, url_prefix="/api/auth")

# Initialize database
init_auth_db()
seed_default_admin()


@app.route("/health")
def root_health():
    return health()


if __name__ == "__main__":
    port = int(os.environ.get("AUTH_SERVICE_PORT", DEFAULT_PORTS["auth"]))
    app.run(host="0.0.0.0", port=port, debug=False)
