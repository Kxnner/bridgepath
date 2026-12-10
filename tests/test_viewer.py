import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bridgepath import case, config, web
from bridgepath.store import open_case_store, update_catalog

CATALOG = Path(__file__).resolve().parents[1] / "catalog/katalog.rl"


@pytest.mark.parametrize("model", [None, ""])
def test_viewer_opens_a_saved_case_without_models(monkeypatch, tmp_path, caplog, model):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    if model is None:
        monkeypatch.delenv("BRIDGEPATH_LLM", raising=False)
    else:
        (tmp_path / ".env").write_text("BRIDGEPATH_LLM=ollama:configured\n")
        monkeypatch.setenv("BRIDGEPATH_LLM", model)
    monkeypatch.setenv("BRIDGEPATH_EMBEDDINGS", "unused")
    monkeypatch.setenv("BRIDGEPATH_CATALOG", str(CATALOG))
    data = tmp_path / "saved cases"
    monkeypatch.setenv("BRIDGEPATH_DATA_DIR", str(data))
    store = data / "trip"
    data.mkdir()
    with open_case_store(store) as conn:
        update_catalog(CATALOG, conn)
        case.new_case(conn, "trip")
        case.set_goal(conn, "trip", "school-trip-support")
        case.hold_document(conn, "trip", "basic-income-notice")

    def unexpected(*args):
        pytest.fail("Viewer startup must skip model checks and indexing")

    monkeypatch.setattr(web.semantic, "ensure_index", unexpected)
    monkeypatch.setattr(web, "check_models", unexpected)
    apps = []
    monkeypatch.setattr(web.uvicorn, "run", lambda app, **_: apps.append(app))
    web.main()
    app, = apps
    with TestClient(app, base_url="http://localhost") as client:
        assert "chat is off" in caplog.text
        assert client.get("/").status_code == 200
        assert client.get("/api/model").json()["provider"] == ""
        assert client.post("/api/sessions", json={}).status_code == 403
        response = client.post("/api/sessions", json={"case_id": "trip"})
        event = json.loads(next(line[6:] for line in response.text.splitlines()
                                if line.startswith("data: ")))
        assert event["type"] == "graph_update"
        assert any(edge.get("recommended") and edge["source"] == "but-school-trip-basic-income"
                   for edge in event["graph"]["edges"])
        assert "ACHIEVES" in event["query"]["cypher"]
        assert Path(shlex.split(event["query"]["cli"])[2]).resolve() == store.resolve()
        path = f"/api/sessions/{event['session_id']}"
        assert client.post(path + "/messages", json={"text": "Hi"}).status_code == 403
        assert client.delete(path).status_code == 403
        assert client.post(path + "/close").status_code == 200


def test_cases_cli_only_needs_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIDGEPATH_LLM", "")
    monkeypatch.setenv("BRIDGEPATH_EMBEDDINGS", "unused")
    monkeypatch.setenv("BRIDGEPATH_MAX_CALLS", "unused")
    monkeypatch.setenv("BRIDGEPATH_DATA_DIR", str(tmp_path))
    with open_case_store(tmp_path / "saved-case"):
        pass
    result = subprocess.run([sys.executable, "-m", "bridgepath.cases", "list"],
                            check=True, capture_output=True, text=True)
    assert result.stdout.split()[0] == "saved-case"
