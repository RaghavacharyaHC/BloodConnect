"""
BloodConnect Analytics Service API Routes
Aggregates inventory distributions, demand-supply balance, expiry trends,
and provides statistical shortage prediction using Pandas.
"""

from datetime import datetime
from typing import Dict, Any, List
import pandas as pd
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient
from models.db import SERVICE_NAME

analytics_bp = Blueprint("analytics", __name__)

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]


def _fetch_live_stock_data() -> List[Dict[str, Any]]:
    """Fetches real-time stock batches from Inventory Service."""
    try:
        inv_client = ServiceClient(get_service_url("inventory"), default_timeout=3.0)
        res = inv_client.get("/api/inventory/stock")
        if res.status_code == 200:
            return res.json().get("data", [])
    except Exception:
        pass
    return []


def _fetch_live_requests() -> List[Dict[str, Any]]:
    """Fetches active emergency requests from Emergency Service."""
    try:
        emerg_client = ServiceClient(get_service_url("emergency"), default_timeout=3.0)
        res = emerg_client.get("/api/emergency/requests")
        if res.status_code == 200:
            return res.json().get("data", [])
    except Exception:
        pass
    return []


@analytics_bp.route("/overview", methods=["GET"])
def get_analytics_overview():
    """
    Computes real-time executive analytics across inventory and demand:
    - Blood group-wise availability
    - Component-wise stock counts
    - Blood bank-wise totals
    - Shortage detection alerts
    """
    stock_items = _fetch_live_stock_data()
    active_requests = _fetch_live_requests()

    if stock_items:
        df_stock = pd.DataFrame(stock_items)
    else:
        df_stock = pd.DataFrame(columns=["blood_group", "component", "units_available", "blood_bank_name", "city"])

    # 1. Blood group-wise availability
    if not df_stock.empty and "blood_group" in df_stock.columns:
        group_summary = df_stock.groupby("blood_group")["units_available"].sum().to_dict()
    else:
        group_summary = {}
    # Ensure all 8 groups are represented
    full_group_summary = {bg: int(group_summary.get(bg, 0)) for bg in BLOOD_GROUPS}

    # 2. Component distribution
    if not df_stock.empty and "component" in df_stock.columns:
        comp_summary = {str(k): int(v) for k, v in df_stock.groupby("component")["units_available"].sum().to_dict().items()}
    else:
        comp_summary = {"Whole Blood": 0, "Red Blood Cells": 0, "Platelets": 0, "Plasma": 0}

    # 3. Blood bank-wise availability
    if not df_stock.empty and "blood_bank_name" in df_stock.columns:
        bank_summary = {str(k): int(v) for k, v in df_stock.groupby("blood_bank_name")["units_available"].sum().to_dict().items()}
    else:
        bank_summary = {}

    # 4. Demand vs Availability
    demand_by_group = {}
    for req in active_requests:
        bg = req.get("blood_group")
        needed = req.get("units_required", 0) - req.get("units_fulfilled", 0)
        if bg and needed > 0:
            demand_by_group[bg] = demand_by_group.get(bg, 0) + needed

    shortages = []
    for bg in BLOOD_GROUPS:
        avail = full_group_summary.get(bg, 0)
        demand = demand_by_group.get(bg, 0)
        status = "CRITICAL SHORTAGE" if avail < demand or avail <= 2 else ("LOW RESERVE" if avail <= 4 else "ADEQUATE")
        if status != "ADEQUATE":
            shortages.append({
                "blood_group": bg,
                "available_units": avail,
                "demand_units": demand,
                "deficit": max(0, demand - avail),
                "severity": status,
            })

    total_available_units = sum(full_group_summary.values())
    total_active_demands = sum(demand_by_group.values())

    return json_success({
        "timestamp": datetime.now().isoformat(),
        "total_available_units": total_available_units,
        "total_active_demands": total_active_demands,
        "blood_group_inventory": full_group_summary,
        "component_distribution": comp_summary,
        "blood_bank_inventory": bank_summary,
        "shortages": shortages,
    })


@analytics_bp.route("/predictions/shortages", methods=["GET"])
def predict_shortages():
    """
    Predictive analytics engine using Pandas statistical burn-rate projection over 7 & 14 days.
    IMPORTANT: Clearly labeled as synthetic demonstration data.
    Never described as medically validated or clinically guaranteed.
    """
    days = int(request.args.get("horizon_days", 7))
    stock_items = _fetch_live_stock_data()
    requests_data = _fetch_live_requests()

    df_stock = pd.DataFrame(stock_items) if stock_items else pd.DataFrame(columns=["blood_group", "units_available"])
    if not df_stock.empty and "blood_group" in df_stock.columns:
        current_stock = df_stock.groupby("blood_group")["units_available"].sum().to_dict()
    else:
        current_stock = {}

    # Synthetic baseline daily demand rates (units/day) for college community simulation
    daily_burn_rate = {
        "O+": 1.8, "A+": 1.4, "B+": 1.5, "AB+": 0.6,
        "O-": 0.9, "A-": 0.5, "B-": 0.5, "AB-": 0.3,
    }

    projections = []
    for bg in BLOOD_GROUPS:
        current = int(current_stock.get(bg, 5))
        burn = daily_burn_rate.get(bg, 1.0)
        projected_depletion_days = round(current / burn, 1) if burn > 0 else 99.0
        projected_units_at_horizon = max(0, int(current - (burn * days)))
        risk_level = "HIGH RISK" if projected_depletion_days <= days else ("MODERATE RISK" if projected_depletion_days <= days * 1.5 else "LOW RISK")

        projections.append({
            "blood_group": bg,
            "current_units": current,
            "burn_rate_units_per_day": burn,
            "projected_depletion_days": projected_depletion_days,
            "projected_units_remaining": projected_units_at_horizon,
            "risk_assessment": risk_level,
        })

    return json_success({
        "horizon_days": days,
        "is_synthetic_demonstration": True,
        "model_architecture": "Statistical Moving-Average Demand Burn Projections",
        "regulatory_disclaimer": "DISCLAIMER: This predictive model uses synthetic demonstration parameters for hackathon presentation purposes only. It is NOT medically validated, FDA/CE certified, or clinically guaranteed. Actual emergency supply decisions must be made by qualified medical personnel.",
        "forecasts": projections,
    })


@analytics_bp.route("/health", methods=["GET"])
def health():
    """Service health check."""
    db_ok = False
    try:
        conn = get_service_db(SERVICE_NAME)
        conn.execute("SELECT 1").fetchone()
        conn.close()
        db_ok = True
    except Exception:
        db_ok = False

    return jsonify({
        "status": "healthy" if db_ok else "degraded",
        "service": "analytics-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
