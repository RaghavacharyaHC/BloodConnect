"""
BloodConnect User & Verification Microservice Entrypoint
Port: 5002
"""

import os
import sys

# Ensure parent directory and service directory are in sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask
from models.db import init_user_db
from routes.user_routes import user_bp
from shared.configuration.config import get_secret_key, DEFAULT_PORTS

app = Flask(__name__)
app.secret_key = get_secret_key()

app.register_blueprint(user_bp, url_prefix="/api/users")
init_user_db()


@app.route("/health")
def root_health():
    from routes.user_routes import health
    return health()


if __name__ == "__main__":
    port = int(os.environ.get("USER_SERVICE_PORT", DEFAULT_PORTS["user"]))
    app.run(host="0.0.0.0", port=port, debug=False)
