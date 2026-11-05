"""
BloodConnect Frontend Web Controllers (API Gateway Web Layer)
Bridges user-facing Jinja2 templates with underlying microservices via REST.
Preserves existing design and adds role-based dashboards, inventory, and emergency portals.
"""

import os
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    session,
    abort,
    Response,
    jsonify,
    current_app,
)
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient
from qr_service import generate_qr_png_bytes

frontend_bp = Blueprint("frontend", __name__)


def get_public_url(endpoint: str, **values) -> str:
    """Builds canonical public URL for QR codes and profile links."""
    base_url = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if base_url:
        path = url_for(endpoint, **values)
        return f"{base_url.rstrip('/')}{path}"
    return url_for(endpoint, _external=True, **values)


@frontend_bp.route("/")
def home():
    """Renders BloodConnect homepage."""
    return render_template("index.html")


@frontend_bp.route("/find-blood", methods=["GET"])
def find_blood():
    """
    Search route to find blood availability by blood group, city, and units.
    Queries both Inventory Service (for verified blood banks) and User Service (for consented donors).
    """
    blood_group = request.args.get("blood_group", "").strip().upper()
    city = request.args.get("city", "").strip()
    units = request.args.get("units", "1").strip()

    has_searched = bool(blood_group or city)
    sample_results = []
    community_donors = []

    if has_searched:
        # Query Inventory Service for blood banks
        try:
            inv_client = ServiceClient(get_service_url("inventory"), default_timeout=3.0)
            res = inv_client.get(f"/api/inventory/stock?blood_group={blood_group}&city={city}")
            if res.status_code == 200:
                stock_data = res.json().get("data", [])
                for item in stock_data:
                    sample_results.append({
                        "name": item.get("blood_bank_name"),
                        "city": item.get("city"),
                        "blood_group": item.get("blood_group"),
                        "component": item.get("component"),
                        "units_available": item.get("units_available"),
                        "contact": "+91 1800-BLOOD-HELP",
                        "status": item.get("status", "Available"),
                        "is_sample": False,
                    })
        except Exception:
            pass

        # Query User Service for available community donors (masked phone numbers)
        try:
            user_client = ServiceClient(get_service_url("user"), default_timeout=3.0)
            res = user_client.get(f"/api/users/search-donors?blood_group={blood_group}&city={city}")
            if res.status_code == 200:
                community_donors = res.json().get("data", [])
        except Exception:
            pass

    return render_template(
        "search.html",
        blood_group=blood_group,
        city=city,
        units=units,
        has_searched=has_searched,
        results=sample_results,
        community_donors=community_donors,
    )


@frontend_bp.route("/become-donor", methods=["GET", "POST"])
def become_donor():
    """
    Multi-role registration view.
    Accepts donor, patient, blood_bank_staff, and hospital_staff registrations.
    Public administrator registration is prohibited.
    """
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        role = request.form.get("role", "donor").strip().lower()
        blood_group = request.form.get("blood_group", "").strip().upper()
        age_str = request.form.get("age", "").strip()
        city = request.form.get("city", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()
        institution_name = request.form.get("institution_name", "").strip()
        employee_id = request.form.get("employee_id", "").strip()

        form_data = {
            "name": name,
            "role": role,
            "blood_group": blood_group,
            "age": age_str,
            "city": city,
            "phone": phone,
            "email": email,
            "institution_name": institution_name,
            "employee_id": employee_id,
        }

        # Step 1: Register in Auth Service
        auth_client = ServiceClient(get_service_url("auth"), default_timeout=5.0)
        try:
            auth_res = auth_client.post("/api/auth/register", json_data={
                "email": email,
                "password": password,
                "role": role,
            })
            if auth_res.status_code != 201:
                err_msg = auth_res.json().get("message", "Registration failed in Auth Service.")
                return render_template("become_donor.html", error=err_msg, form_data=form_data)
            auth_payload = auth_res.json().get("data", {})
            user_id = auth_payload.get("user_id")
            session["jwt_token"] = auth_payload.get("access_token")
        except Exception as e:
            return render_template("become_donor.html", error=f"Auth Service unreachable: {e}", form_data=form_data)

        # Step 2: Register Profile in User Service
        user_client = ServiceClient(get_service_url("user"), default_timeout=5.0)
        try:
            profile_payload = {
                "user_id": user_id,
                "name": name,
                "role": role,
                "blood_group": blood_group if role == "donor" else None,
                "age": int(age_str) if age_str and age_str.isdigit() else None,
                "city": city,
                "phone": phone,
                "email": email,
                "institution_name": institution_name,
                "employee_id": employee_id,
            }
            user_res = user_client.post("/api/users/profiles", json_data=profile_payload)
            if user_res.status_code != 201:
                err_msg = user_res.json().get("message", "Profile creation failed in User Service.")
                return render_template("become_donor.html", error=err_msg, form_data=form_data)
            profile_data = user_res.json().get("data", {})
        except Exception as e:
            return render_template("become_donor.html", error=f"User Service unreachable: {e}", form_data=form_data)

        # Store session
        session["user_id"] = user_id
        session["user_role"] = role
        session["user_name"] = name
        session["user_email"] = email

        if role == "donor":
            flash(f"Welcome to BloodConnect, {name}! Your donor pass has been issued.", "success")
            return redirect(url_for("donor_card", donor_id=user_id))
        else:
            flash(f"Welcome, {name}! Your {role.replace('_', ' ').title()} account has been created.", "success")
            return redirect(url_for("dashboard"))

    return render_template("become_donor.html", form_data=None)


@frontend_bp.route("/donor/card/<donor_id>")
def donor_card(donor_id: str):
    """
    Renders Digital Donor ID card.
    Displays donor ID, blood group, masked phone, registration date, and dynamic QR code.
    """
    user_client = ServiceClient(get_service_url("user"), default_timeout=3.0)
    try:
        res = user_client.get(f"/api/users/profiles/{donor_id}")
        if res.status_code != 200:
            # Fallback query by donor ID
            res = user_client.get(f"/api/users/profiles/by-donor-id/{donor_id}")
        if res.status_code != 200:
            abort(404)
        donor = res.json().get("data", {})
    except Exception:
        abort(404)

    profile_url = get_public_url("donor_profile", token=donor.get("qr_token", ""))
    return render_template(
        "donor_card.html",
        donor=donor,
        masked_phone=donor.get("masked_phone"),
        profile_url=profile_url,
    )


@frontend_bp.route("/donor/profile/<token>")
def donor_profile(token: str):
    """
    Public QR-scanned profile page.
    Strictly displays approved public attributes (Donor ID, Name, Blood Group, City, Status).
    Protects email, full phone number, and individual clinical histories.
    """
    user_client = ServiceClient(get_service_url("user"), default_timeout=3.0)
    try:
        res = user_client.get(f"/api/users/profiles/by-token/{token}")
        if res.status_code != 200:
            abort(404)
        donor = res.json().get("data", {})
    except Exception:
        abort(404)

    return render_template("donor_profile.html", donor=donor)


@frontend_bp.route("/donor/qr/<token>.png")
def donor_qr_image(token: str):
    """
    Generates and streams a PNG QR code for the donor's tokenized profile.
    Encodes strictly the public verification URL with zero embedded personal data.
    """
    profile_url = get_public_url("donor_profile", token=token)
    png_bytes = generate_qr_png_bytes(profile_url)
    return Response(png_bytes, mimetype="image/png")


@frontend_bp.route("/login", methods=["GET", "POST"])
def login():
    """Multi-role login interface."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "donor").strip().lower()

        if not email or not password:
            return render_template("login.html", error="Please enter both email and password.", role=role, email=email)

        auth_client = ServiceClient(get_service_url("auth"), default_timeout=5.0)
        try:
            res = auth_client.post("/api/auth/login", json_data={"email": email, "password": password})
            if res.status_code != 200:
                err_msg = res.json().get("message", "Invalid login credentials.")
                return render_template("login.html", error=err_msg, role=role, email=email)

            data = res.json().get("data", {})
            user_id = data.get("user_id")
            user_role = data.get("role")
            token = data.get("access_token")

            session["jwt_token"] = token
            session["user_id"] = user_id
            session["user_role"] = user_role
            session["user_email"] = email

            # Fetch user's name from User Service
            try:
                user_client = ServiceClient(get_service_url("user"), default_timeout=3.0)
                ures = user_client.get(f"/api/users/profiles/{user_id}")
                if ures.status_code == 200:
                    profile = ures.json().get("data", {})
                    session["user_name"] = profile.get("name", "User")
                    if profile.get("institution_name"):
                        session["hospital_name"] = profile.get("institution_name")
            except Exception:
                session["user_name"] = email

            flash(f"Welcome back, {session.get('user_name')}!", "success")

            if user_role == "donor":
                return redirect(url_for("donor_card", donor_id=user_id))
            else:
                return redirect(url_for("dashboard"))

        except Exception as e:
            return render_template("login.html", error=f"Auth Service error: {e}", role=role, email=email)

    return render_template("login.html")


@frontend_bp.route("/logout")
def logout():
    """Signs user out and clears session cookies."""
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("home"))


@frontend_bp.route("/dashboard")
def dashboard():
    """Role-aware dashboard landing page."""
    role = session.get("user_role")
    user_id = session.get("user_id")

    if not role or not user_id:
        flash("Please log in to access your dashboard.", "info")
        return redirect(url_for("login"))

    return render_template("dashboard.html", role=role, user_id=user_id)


@frontend_bp.route("/inventory-portal")
def inventory_portal():
    """Real-time blood bank inventory and transactions portal."""
    return render_template("inventory.html")


@frontend_bp.route("/emergency-portal")
def emergency_portal():
    """Emergency blood coordination and donor matching portal."""
    return render_template("emergency.html")


@frontend_bp.route("/analytics-portal")
def analytics_portal():
    """Executive inventory analytics and predictive intelligence portal."""
    return render_template("analytics.html")


@frontend_bp.route("/verification-portal")
def verification_portal():
    """Institutional staff verification and KYC review portal."""
    return render_template("verification.html")
