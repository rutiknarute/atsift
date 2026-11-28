from scripts import discover_greenhouse_boards as discovery


def test_verification_requires_dated_description_and_https(monkeypatch):
    monkeypatch.setattr(discovery.greenhouse, "fetch_json", lambda url: {"name": "Acme"})
    job = {"title": "Engineer", "job_id": "1", "url": "https://example.com/job",
           "description": "Build software", "posted_at": "2026-09-13", "location": "Boston, MA"}
    monkeypatch.setattr(discovery.greenhouse, "fetch", lambda company: [job])
    assert discovery.check({"slug": "acme"})["status"] == "verified"
    for field in ("posted_at", "description", "url", "title", "job_id"):
        incomplete = {**job, field: ""}
        monkeypatch.setattr(discovery.greenhouse, "fetch", lambda company: [incomplete])
        assert discovery.check({"slug": "acme"})["status"] == "empty-or-unusable"


def test_test_tenant_not_promoted(monkeypatch):
    monkeypatch.setattr(discovery.greenhouse, "fetch_json", lambda url: {"name": "Acme Sandbox"})
    monkeypatch.setattr(discovery.greenhouse, "fetch", lambda company: None)
    assert discovery.check({"slug": "acme"})["status"] == "excluded-name"


def test_provider_error_is_recorded(monkeypatch):
    def unavailable(url):
        raise RuntimeError("http 429")
    monkeypatch.setattr(discovery.greenhouse, "fetch_json", unavailable)
    result = discovery.check({"slug": "acme"})
    assert result["status"] == "unconfirmed"
    assert result["error"] == "http 429"
