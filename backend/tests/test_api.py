from datetime import date, timedelta


def _create_vendor(client, name="Acme Supplies"):
    response = client.post("/api/vendors", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def _create_invoice(client, vendor_id, number="INV-001", amount="25000.00", **overrides):
    payload = {
        "vendor_id": vendor_id,
        "invoice_number": number,
        "amount": amount,
        "issue_date": "2026-01-01",
        "due_date": "2026-01-31",
    }
    payload.update(overrides)
    return client.post("/api/invoices", json=payload)


def test_health(client):
    for path in ["/health", "/api/health"]:
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "database": "ok"}


def test_create_and_list_vendor(client):
    vendor = _create_vendor(client)
    assert vendor["name"] == "Acme Supplies"
    assert vendor["id"] > 0
    response = client.get("/api/vendors")
    assert response.status_code == 200
    assert [v["id"] for v in response.json()] == [vendor["id"]]


def test_create_invoice_returns_decimal_string(client):
    vendor = _create_vendor(client)
    response = _create_invoice(client, vendor["id"], amount="25000.5")
    assert response.status_code == 201, response.text
    invoice = response.json()
    assert invoice["amount"] == "25000.50"
    assert invoice["currency"] == "INR"
    assert invoice["status"] == "draft"
    assert invoice["vendor_name"] == "Acme Supplies"
    assert invoice["is_overdue"] is False


def test_invoice_validation_errors(client):
    vendor = _create_vendor(client)
    assert _create_invoice(client, vendor["id"], amount="-1.00").status_code == 422
    assert _create_invoice(client, vendor["id"], amount="10.999").status_code == 422
    assert _create_invoice(client, vendor["id"], amount="abc").status_code == 422
    assert _create_invoice(client, 999).status_code == 404
    assert (
        _create_invoice(
            client, vendor["id"], issue_date="2026-02-10", due_date="2026-02-09"
        ).status_code
        == 422
    )
    assert _create_invoice(client, vendor["id"]).status_code == 201
    assert _create_invoice(client, vendor["id"]).status_code == 409


def test_update_and_status_flow(client):
    vendor = _create_vendor(client)
    invoice = _create_invoice(client, vendor["id"]).json()

    response = client.patch(
        f"/api/invoices/{invoice['id']}",
        json={"amount": "30000.00", "description": "Revised"},
    )
    assert response.status_code == 200
    assert response.json()["amount"] == "30000.00"
    assert response.json()["description"] == "Revised"

    response = client.patch(f"/api/invoices/{invoice['id']}/status", json={"status": "approved"})
    assert response.status_code == 409

    response = client.patch(
        f"/api/invoices/{invoice['id']}/status", json={"status": "pending_approval"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "pending_approval"

    response = client.patch(f"/api/invoices/{invoice['id']}", json={"amount": "1.00"})
    assert response.status_code == 422

    assert (
        client.patch(
            f"/api/invoices/{invoice['id']}/status", json={"status": "approved"}
        ).status_code
        == 200
    )
    assert (
        client.patch(f"/api/invoices/{invoice['id']}/status", json={"status": "paid"}).status_code
        == 200
    )
    assert (
        client.patch(f"/api/invoices/{invoice['id']}/status", json={"status": "rejected"}).status_code
        == 409
    )


def test_missing_records_return_404(client):
    assert client.get("/api/invoices/12345").status_code == 404
    assert client.patch("/api/invoices/12345", json={"amount": "10.00"}).status_code == 404
    assert (
        client.patch("/api/invoices/12345/status", json={"status": "paid"}).status_code == 404
    )


def test_list_filters_and_summary(client):
    vendor = _create_vendor(client)
    overdue = _create_invoice(client, vendor["id"], "INV-1", amount="1000.00").json()
    client.patch(f"/api/invoices/{overdue['id']}/status", json={"status": "pending_approval"})
    _create_invoice(client, vendor["id"], "INV-2", amount="250.50")

    response = client.get("/api/invoices", params={"status": "draft"})
    assert response.status_code == 200
    assert [inv["invoice_number"] for inv in response.json()] == ["INV-2"]

    future_today = (date.today() + timedelta(days=400)).isoformat()
    response = client.get("/api/invoices", params={"overdue": True, "today": future_today})
    assert response.status_code == 200
    assert [inv["invoice_number"] for inv in response.json()] == ["INV-1"]
    assert response.json()[0]["is_overdue"] is True

    response = client.get("/api/summary", params={"today": future_today})
    assert response.status_code == 200
    summary = response.json()
    assert summary["total_vendors"] == 1
    assert summary["total_invoices"] == 2
    assert summary["total_payable_amount"] == "1000.00"
    assert summary["overdue_amount"] == "1000.00"
    assert summary["amounts_by_status"]["draft"] == "250.50"


def test_update_invoice_number_conflict(client):
    vendor = _create_vendor(client)
    first = _create_invoice(client, vendor["id"], "INV-1").json()
    _create_invoice(client, vendor["id"], "INV-2")
    response = client.patch(f"/api/invoices/{first['id']}", json={"invoice_number": "INV-2"})
    assert response.status_code == 409
    reloaded = client.get(f"/api/invoices/{first['id']}").json()
    assert reloaded["invoice_number"] == "INV-1"
