def _auth(client, email="support-user@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Nsengi", "organization_name": "Support Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_support_home_lists_preloaded_questions(client):
    token = _auth(client)
    response = client.get("/api/v1/support", headers=_headers(token))
    assert response.status_code == 200, response.text
    body = response.json()
    titles = [row["id"] for row in body["topics"]]
    assert "pending_withdraw" in titles
    assert "pending_deposit" in titles
    assert "account_closure" in titles
    assert "asset_transfer" in titles
    assert body["greeting"] == "Nsengi"
    assert body["open_items"] == []


def test_support_answers_a_pending_withdrawal_question_without_leaking_other_logins(client, monkeypatch):
    token = _auth(client, "support-asker@tradeguard.example")
    other = _auth(client, "support-other@tradeguard.example")

    def fake_answer(key, db, thread, question, snapshot):
        assert "support-other" not in snapshot
        assert "Open items:" in snapshot
        return "Your withdrawal stays pending until it is approved."

    monkeypatch.setattr("app.services.support_service._deepseek", fake_answer)
    monkeypatch.setattr("app.services.support_service.get_settings", lambda: type("S", (), {"deepseek_api_key": "test-key"})())

    asked = client.post(
        "/api/v1/support/ask",
        headers=_headers(token),
        json={"message": "Why is my withdrawal still pending?", "topic": "pending_withdraw"},
    )
    assert asked.status_code == 200, asked.text
    body = asked.json()
    assert body["messages"][-1]["role"] == "assistant"
    assert "pending" in body["messages"][-1]["body"].lower()
    thread_id = body["id"]

    hidden = client.get(f"/api/v1/support/threads/{thread_id}", headers=_headers(other))
    assert hidden.status_code == 404

    again = client.get("/api/v1/support", headers=_headers(token))
    assert again.status_code == 200
    assert again.json()["threads"][0]["id"] == thread_id


def test_support_falls_back_when_deepseek_is_not_configured(client, monkeypatch):
    token = _auth(client, "support-fallback@tradeguard.example")
    monkeypatch.setattr("app.services.support_service.get_settings", lambda: type("S", (), {"deepseek_api_key": ""})())
    asked = client.post(
        "/api/v1/support/ask",
        headers=_headers(token),
        json={"message": "How do I close my Maestro account?", "topic": "account_closure"},
    )
    assert asked.status_code == 200, asked.text
    assert "close" in asked.json()["messages"][-1]["body"].lower()
