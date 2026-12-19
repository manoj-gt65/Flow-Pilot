from fastapi.testclient import TestClient

from app.main import app


def test_local_dashboard_and_benchmark_api():
    with TestClient(app) as client:
        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert "FlowPilot" in dashboard.text
        css = client.get("/styles.css")
        assert css.status_code == 200
        result = client.post("/api/v1/benchmarks/run?candidates=5&seed=2026")
        assert result.status_code == 200
        report = result.json()
        assert report["benchmark_type"] == "simulated_discrete_event"
        assert {row["strategy"] for row in report["results"]} == {
            "fifo",
            "round_robin",
            "cars",
            "kubernetes",
        }


def test_dashboard_script_defines_render_and_every_nav_page_has_a_title():
    """Regression: the original app.js called render() but never defined it, so the page
    never refreshed and the header always said 'Backend unavailable'."""
    import re

    with TestClient(app) as client:
        script = client.get("/app.js").text
        html = client.get("/").text
    assert "function render(" in script
    pages = re.findall(r'data-page="([a-z]+)"', html)
    assert "compare" in pages and "scheduler" in pages
    for page in pages:
        assert re.search(rf"\b{page}:'", script), f"no title/renderer entry for page {page!r}"
