from backend import security


def test_limit_applies_per_ip_and_endpoint_returns_429(client, settings, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_min", 2)
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    first = {"x-forwarded-for": "1.1.1.1"}
    body = {"url": "http://localhost/a.mp4"}
    codes = [client.post("/api/videos/analyze", json=body, headers=first).status_code
             for _ in range(3)]
    assert codes == [400, 400, 429]
    blocked = client.post("/api/chat", json={"question": "hi"}, headers=first)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) >= 1
    other = client.post("/api/videos/analyze", json=body, headers={"x-forwarded-for": "2.2.2.2"})
    assert other.status_code == 400
    assert client.get("/api/videos", headers=first).status_code == 200


def test_forwarded_header_is_ignored_without_a_trusted_proxy(client, settings, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_min", 1)
    codes = [
        client.post("/api/videos/analyze", json={"url": "http://localhost/a.mp4"},
                    headers={"x-forwarded-for": f"9.9.9.{i}"}).status_code for i in range(2)
    ]
    assert codes == [400, 429]


def test_window_slides(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    limiter = security.SlidingWindowLimiter(60)
    assert limiter.retry_after("ip", 1) == 0
    assert limiter.retry_after("ip", 1) == 60
    now[0] = 161
    assert limiter.retry_after("ip", 1) == 0
