from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_capabilities_lists_ten_methods():
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    assert len(response.json()["design_methods"]) == 10
    assert response.json()["implementation_status"] == "partial"
    assert response.json()["available_methods"] == ["D01", "D02", "D03", "D06", "D09", "D10"]
