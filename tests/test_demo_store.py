"""The committed demo store must open read-only and keep its correction history."""
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]


def test_committed_demo_store_opens_with_correction_history() -> None:
    query = (ROOT / "demo/queries/correction.cypher").read_text()
    with relate.connect(str(ROOT / "demo/store/klassenfahrt"), read_only=True) as conn:
        row = conn.execute(query, {"case": "klassenfahrt"}).fetchone()
    assert row["oldFactClosed"] and row["newFactActive"]
    assert row["held"] == ["basic-income-notice"]
