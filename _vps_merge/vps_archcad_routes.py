"""ArchCAD Flask routes. Register on the existing app without replacing app.py."""
import os
import sys
from dataclasses import fields as _dc_fields

from flask import jsonify, render_template, request

_ENGINE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "archcad_engine")


def _ensure_engine_path():
    if _ENGINE_DIR not in sys.path:
        sys.path.insert(0, _ENGINE_DIR)


def _settings_from_json(data):
    _ensure_engine_path()
    from estimator import EstimatorSettings

    settings = EstimatorSettings()
    if not isinstance(data, dict):
        return settings
    for field in _dc_fields(EstimatorSettings):
        if field.name not in data:
            continue
        value = data[field.name]
        type_name = str(getattr(field.type, "__name__", field.type))
        try:
            if type_name.startswith("list"):
                setattr(settings, field.name, list(value) if not isinstance(value, list) else value)
            elif type_name == "bool":
                if isinstance(value, str):
                    setattr(settings, field.name, value.strip().lower() in ("1", "true", "yes", "on"))
                else:
                    setattr(settings, field.name, bool(value))
            elif type_name == "int":
                setattr(settings, field.name, int(float(value)))
            elif type_name == "float":
                setattr(settings, field.name, float(value))
            else:
                setattr(settings, field.name, value)
        except (TypeError, ValueError):
            continue
    return settings


def register_archcad(app, load_content, get_schema_json):
    from archcad_billing import register_archcad_billing
    register_archcad_billing(app)

    if "archcad_manual" not in app.view_functions:
        @app.route("/archcad/manual")
        def archcad_manual():
            content = load_content()
            return render_template(
                "archcad_manual.html",
                data=content,
                schema=get_schema_json(content, page_key="archcad-manual"),
            )

    if "archcad_landing" in app.view_functions:
        return

    @app.route("/archcad")
    def archcad_landing():
        content = load_content()
        return render_template(
            "archcad_landing.html",
            data=content,
            schema=get_schema_json(content, page_key="archcad"),
        )

    @app.route("/archcad/app")
    def archcad_app():
        content = load_content()
        return render_template(
            "archcad_app.html",
            data=content,
            schema=get_schema_json(content, page_key="archcad-app"),
        )

    @app.route("/archcad/api/estimate", methods=["POST"])
    def archcad_api_estimate():
        _ensure_engine_path()
        from estimator import MaterialEstimator

        payload = request.get_json(silent=True) or {}
        items = payload.get("items") or []
        if not isinstance(items, list):
            return jsonify({"error": "items must be a list"}), 400
        report = MaterialEstimator().run(items, _settings_from_json(payload.get("settings") or {}))
        return jsonify({
            "categories": report.categories(),
            "source": report.meta or {},
            "lines": [
                {
                    "category": line.category,
                    "description": line.description,
                    "qty": line.qty_str(),
                    "unit": line.unit,
                    "notes": line.notes,
                }
                for line in report.lines
            ],
            "csv": report.to_csv(),
            "text": report.to_plain_text(),
        })

    @app.route("/archcad/api/code-check", methods=["POST"])
    def archcad_api_code_check():
        _ensure_engine_path()
        from estimator import CodeChecker
        from code_tables import KY_DEFAULTS

        payload = request.get_json(silent=True) or {}
        items = payload.get("items") or []
        if not isinstance(items, list):
            return jsonify({"error": "items must be a list"}), 400
        report = CodeChecker().run(
            items,
            _settings_from_json(payload.get("settings") or {}),
            dict(KY_DEFAULTS),
        )
        return jsonify({
            "issues": [
                {
                    "element": issue.element,
                    "location": issue.location,
                    "check": issue.check,
                    "required": issue.required,
                    "provided": issue.provided,
                    "severity": issue.severity,
                }
                for issue in report.issues
            ],
            "errors": len(report.errors()),
            "warnings": len(report.warnings()),
            "ok": len(report.ok_items()),
            "text": report.to_plain_text(),
            "csv": report.to_csv(),
        })
