"""
BloodConnect API Gateway Main Entrypoint
Port: 5000 (Central Ingress for Frontend and External Clients)
Unified Reverse Proxy, Authentication Ingress, and Web Controller
"""

import os
import sys
import requests
from flask import Flask, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

# Add root directory to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from shared.configuration.config import get_secret_key, get_service_url, DEFAULT_PORTS
from routes.proxy_routes import proxy_bp, SERVICE_MAP
from routes.frontend_routes import (
    frontend_bp,
    get_public_url,
    home,
    find_blood,
    become_donor,
    donor_card,
    donor_profile,
    donor_qr_image,
    login,
    logout,
    dashboard,
    inventory_portal,
    emergency_portal,
    analytics_portal,
    verification_portal,
)

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)

app.secret_key = get_secret_key()
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.jinja_env.globals["get_public_url"] = get_public_url

# Register Route Blueprints
app.register_blueprint(proxy_bp, url_prefix="/api")

# Register direct web rules with exact monolithic endpoint names for seamless compatibility
app.add_url_rule("/", "home", home, methods=["GET"])
app.add_url_rule("/find-blood", "find_blood", find_blood, methods=["GET"])
app.add_url_rule("/become-donor", "become_donor", become_donor, methods=["GET", "POST"])
app.add_url_rule("/donor/card/<donor_id>", "donor_card", donor_card, methods=["GET"])
app.add_url_rule("/donor/profile/<token>", "donor_profile", donor_profile, methods=["GET"])
app.add_url_rule("/donor/qr/<token>.png", "donor_qr_image", donor_qr_image, methods=["GET"])
app.add_url_rule("/login", "login", login, methods=["GET", "POST"])
app.add_url_rule("/logout", "logout", logout, methods=["GET"])
app.add_url_rule("/dashboard", "dashboard", dashboard, methods=["GET"])
app.add_url_rule("/inventory-portal", "inventory_portal", inventory_portal, methods=["GET"])
app.add_url_rule("/emergency-portal", "emergency_portal", emergency_portal, methods=["GET"])
app.add_url_rule("/analytics-portal", "analytics_portal", analytics_portal, methods=["GET"])
app.add_url_rule("/verification-portal", "verification_portal", verification_portal, methods=["GET"])


@app.route("/health", methods=["GET"])
@app.route("/api/health", methods=["GET"])
def health_check():
    """API Gateway standalone health check."""
    return jsonify({
        "status": "healthy",
        "service": "api-gateway",
        "version": "2.0.0",
        "architecture": "Microservices Ingress",
        "database": "connected",
        "app": "BloodConnect",
    }), 200


@app.route("/health/all", methods=["GET"])
@app.route("/api/health/all", methods=["GET"])
def aggregate_health():
    """
    Comprehensive health check polling all 8 microservices.
    Returns status of the entire BloodConnect ecosystem.
    """
    services_to_check = {
        "auth": get_service_url("auth"),
        "user": get_service_url("user"),
        "inventory": get_service_url("inventory"),
        "emergency": get_service_url("emergency"),
        "history": get_service_url("history"),
        "notification": get_service_url("notification"),
        "analytics": get_service_url("analytics"),
        "audit": get_service_url("audit"),
    }

    results = {}
    all_healthy = True

    for name, base_url in services_to_check.items():
        try:
            r = requests.get(f"{base_url}/health", timeout=1.5)
            if r.status_code == 200:
                try:
                    results[name] = r.json()
                except Exception:
                    results[name] = {"status": "healthy", "service": name}
            else:
                results[name] = {"status": "degraded", "code": r.status_code}
                all_healthy = False
        except Exception as e:
            results[name] = {"status": "unreachable", "error": str(e)}
            all_healthy = False

    return jsonify({
        "status": "healthy" if all_healthy else "degraded",
        "gateway": "healthy",
        "services": results,
    }), 200 if all_healthy else 207


@app.route("/health/<service_name>", methods=["GET"])
@app.route("/api/health/<service_name>", methods=["GET"])
def single_service_health(service_name: str):
    """Health check for an individual microservice."""
    clean_name = service_name.lower().replace("-service", "")
    target = SERVICE_MAP.get(clean_name, clean_name)
    base_url = get_service_url(target)

    try:
        r = requests.get(f"{base_url}/health", timeout=2.0)
        try:
            data = r.json()
        except Exception:
            data = {"status": "healthy" if r.status_code == 200 else "degraded", "raw": r.text[:200]}
        return jsonify(data), r.status_code
    except Exception as e:
        return jsonify({
            "status": "unreachable",
            "service": target,
            "error": str(e),
        }), 503


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"status": "error", "message": "API endpoint not found."}), 404
    return render_template("index.html"), 404


if __name__ == "__main__":
    port = int(os.environ.get("GATEWAY_PORT", DEFAULT_PORTS["gateway"]))
    app.run(host="0.0.0.0", port=port, debug=False)
