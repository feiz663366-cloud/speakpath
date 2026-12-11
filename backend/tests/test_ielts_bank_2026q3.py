"""Coverage and answer-alignment checks for the 2026 Sep-Dec source bank."""
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.ielts_routes import _find_script, load_topics
from app.main import app


DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "ielts_topics_2026q3.json"
client = TestClient(app)


def _all(data, part):
    return [item for family in data["families"] for item in family[part]]


def test_2026q3_source_coverage_and_qas():
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    p1, p2, p3 = (_all(data, part) for part in ("part1", "part2", "part3"))

    assert len(p1) == 38
    assert sum(len(item["questions"]) for item in p1) == 149
    assert len(p2) == 68
    assert sum(len(item["asks"]) for item in p3) == 253
    assert sum(item["source_status"] == "current" for item in p2) == 33
    assert sum(item["source_status"] == "retained" for item in p2) == 35

    assert all(len(item["questions"]) == len(item["answers"]) for item in p1)
    assert all(all(answer and not re.search(r"[\u3400-\u9fff]", answer) for answer in item["answers"]) for item in p1)
    assert all(item["sample_answer"] and not re.search(r"[\u3400-\u9fff]", item["sample_answer"]) for item in p2)
    assert all(len(item["asks"]) == len(item["answers"]) for item in p3)
    assert all(all(answer and not re.search(r"[\u3400-\u9fff]", answer) for answer in item["answers"]) for item in p3)

    p2_ids = {item["id"] for item in p2}
    assert all(item["related_part2_id"] in p2_ids for item in p3)
    assert all(len(item["id"]) <= 64 for item in (*p1, *p2, *p3))
    for item in p2:
        assert _find_script(data, item["id"], "drill_p2")["id"] == item["id"]


def test_2026q3_is_merged_once_and_becomes_active_version():
    data = load_topics()
    assert data["version"] == "2026q3"
    for part, prefix, expected in (("part1", "p1", 38), ("part2", "p2", 68), ("part3", "p3", 126)):
        ids = [item["id"] for item in _all(data, part) if item["id"].startswith(f"{prefix}-q3-")]
        assert len(ids) == len(set(ids)) == expected


def test_topics_api_returns_reference_answers_for_bank_page():
    response = client.get("/api/v1/ielts/topics")
    assert response.status_code == 200
    families = {family["key"]: family for family in response.json()["families"]}

    part1 = next(item for item in families["places"]["part1"] if item["id"] == "p1-q3-travelling-01")
    part2 = next(item for item in families["places"]["part2"] if item["id"] == "p2-q3-places-a-city-that-you-have-been-to-and-would-l-25")
    part3 = next(item for item in families["places"]["part3"] if item["id"] == "p3-q3-places-a-city-that-you-have-been-to-and-would-l-25")

    assert len(part1["questions"]) == len(part1["answers"]) > 0
    assert part2["cue_card"] and part2["sample_answer"]
    assert len(part3["questions"]) == len(part3["answers"]) > 0
