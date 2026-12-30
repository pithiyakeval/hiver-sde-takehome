"""Static guardrails for the synthetic EC2 release layout."""

from pathlib import Path

import yaml


def test_ec2_demo_only_exposes_https_proxy_and_keeps_model_off():
    root = Path(__file__).resolve().parents[1]
    config = yaml.safe_load((root / "compose.ec2.yaml").read_text(encoding="utf-8"))
    services = config["services"]
    assert set(services) == {"db", "migrate", "api", "ui", "web"}
    assert all("ports" not in services[name] for name in ("db", "api", "ui", "migrate"))
    assert services["web"]["ports"] == ["80:80", "443:443"]
    assert services["api"]["environment"]["DEMO_MODE"] == "true"
    assert services["ui"]["environment"]["OPERATOR_AUTH_REQUIRED"] == "true"
    assert services["api"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
