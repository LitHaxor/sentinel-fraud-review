def test_ui_is_served_at_the_root(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "<title>Fraud review</title>" in page.text

    script = client.get("/app.js")
    assert script.status_code == 200
    assert "/api/v1" in script.text
