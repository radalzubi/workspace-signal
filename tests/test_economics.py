from decimal import Decimal

from fastapi.testclient import TestClient

from apps.api.main import app
from apps.api.schemas import UnitEconomicsInput
from apps.api.services.economics import calculate_unit_economics


def test_unit_economics_profit_and_break_even() -> None:
    result = calculate_unit_economics(
        UnitEconomicsInput(
            impressions=100_000,
            ctr=Decimal("0.02"),
            conversion_rate=Decimal("0.04"),
            average_order_value=Decimal("80"),
            commission_rate=Decimal("0.05"),
            ad_cpc=Decimal("0"),
            ai_cost=Decimal("10"),
            infrastructure_cost=Decimal("40"),
        )
    )
    assert result["revenue"] == Decimal("320.00")
    assert result["gross_profit"] == Decimal("270.00")
    assert result["break_even_cpc"] == Decimal("0.16")


def test_ad_clicks_change_profit_on_the_analytics_route() -> None:
    client = TestClient(app, headers={"Authorization": "Bearer test-admin-token"})
    scenario = {
        "impressions": 100_000,
        "ctr": 0.018,
        "conversion_rate": 0.035,
        "average_order_value": 65,
        "commission_rate": 0.06,
        "ai_cost": 15,
        "infrastructure_cost": 45,
    }
    for cpc, profit in [(0, "185.70"), (0.15, "-84.30")]:
        response = client.post("/api/v1/unit-economics", json={**scenario, "ad_cpc": cpc})
        assert response.status_code == 200
        result = response.json()
        assert result["clicks"] == "1800.00"
        assert result["revenue"] == "245.70"
        assert result["gross_profit"] == profit

    invalid = client.post("/api/v1/unit-economics", json={**scenario, "ad_cpc": -0.01})
    assert invalid.status_code == 422
