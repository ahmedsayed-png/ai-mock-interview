"""Tests for User-Controlled Career Track Recommendation, Selection, Configuration & Roadmap Generation."""

import json
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.core.config import settings
from app.graph.roadmap_graph import build_roadmap_graph


def test_job_title_and_resume_recommendations_no_auto_select_and_blocked_before_confirm(client: TestClient):
    # 1. Job Title-based track recommendations
    r_analyze = client.post("/api/v1/roadmap/analyze", json={"job_title": "Data Engineer"})
    assert r_analyze.status_code == 201
    wf = r_analyze.json()
    wf_id = wf["id"]
    assert wf["workflow_status"] == "awaiting_track_selection"
    assert wf["selected_track"] is None
    assert wf["selection_confirmed_at"] is None
    assert len(wf["suggested_tracks"]) >= 4
    track_names = [t["track_name"] for t in wf["suggested_tracks"]]
    assert "Data Engineering" in track_names
    assert "Analytics Engineering" in track_names

    # 2. Roadmap generation is BLOCKED (422) before explicit track confirmation
    r_block_1 = client.post(f"/api/v1/roadmap/workflow/{wf_id}/generate", json={"regenerate": True})
    assert r_block_1.status_code == 422

    r_block_2 = client.post("/api/v1/roadmap/generate", json={"job_role": "Data Engineer"})
    assert r_block_2.status_code == 422

    # 3. User manually selects a NON-top recommended track ('Analytics Engineering')
    non_top = next(t["track_name"] for t in wf["suggested_tracks"] if not t["is_top_recommended"])
    r_sel = client.post(
        f"/api/v1/roadmap/workflow/{wf_id}/select-track",
        json={"track_name": non_top},
    )
    assert r_sel.status_code == 200
    assert r_sel.json()["selected_track"]["track_name"] == non_top
    assert r_sel.json()["selection_confirmed_at"] is not None
    assert r_sel.json()["workflow_status"] == "track_selected"

    # 4. User configures learning preferences
    r_cfg = client.post(
        f"/api/v1/roadmap/workflow/{wf_id}/configure",
        json={
            "skill_level": "intermediate",
            "learning_goal": "Master dbt and SQL dimensional modeling",
            "hours_per_week": 10,
            "preferred_duration_weeks": 6,
            "learning_preference": "practical",
        },
    )
    assert r_cfg.status_code == 200
    assert r_cfg.json()["workflow_status"] == "configured"

    # 5. Active workflow persists on refresh
    r_active_wf = client.get("/api/v1/roadmap/workflow/active")
    assert r_active_wf.status_code == 200
    assert r_active_wf.json()["id"] == wf_id
    assert r_active_wf.json()["selected_track"]["track_name"] == non_top

    # 6. Generate roadmap AFTER confirmation -> succeeds with selected track
    r_gen = client.post(f"/api/v1/roadmap/workflow/{wf_id}/generate", json={"regenerate": True})
    assert r_gen.status_code == 201
    rm = r_gen.json()
    assert rm["selected_track_name"] == non_top
    assert rm["job_role"] == non_top
    assert len(rm["tasks"]) >= 1

    # 7. Complete a task, then change track -> completed task is flagged if irrelevant or preserved if relevant
    t0 = rm["tasks"][0]
    assert client.patch(f"/api/v1/roadmap/tasks/{t0['id']}", json={"status": "completed"}).status_code == 200

    # Switch to a custom track
    r_sel_custom = client.post(
        f"/api/v1/roadmap/workflow/{wf_id}/select-track",
        json={
            "track_name": "Rust Systems Engineering",
            "custom_track_description": "Low-latency Rust systems track",
        },
    )
    assert r_sel_custom.status_code == 200
    r_gen_2 = client.post(f"/api/v1/roadmap/workflow/{wf_id}/generate", json={"regenerate": True})
    assert r_gen_2.status_code == 201
    rm2 = r_gen_2.json()
    assert rm2["selected_track_name"] == "Rust Systems Engineering"
    # Previous completed task from Analytics Engineering is either preserved or listed in irrelevant_completed_tasks
    preserved_keys = {t["task_key"] for t in rm2["tasks"] if t["status"] == "completed"}
    irrelevant_keys = {t["task_key"] for t in rm2["irrelevant_completed_tasks"]}
    assert t0["task_key"] in (preserved_keys | irrelevant_keys)


def test_resume_based_recommendations_and_ownership(client: TestClient):
    api_keys = json.dumps({
        "key-alice": {"actor": "alice-rm", "role": "candidate"},
        "key-bob": {"actor": "bob-rm", "role": "candidate"},
    })
    with patch.object(settings, "AUTH_REQUIRED", True), patch.object(settings, "API_KEYS_JSON", api_keys):
        up = client.post(
            "/api/v1/resumes/upload",
            headers={"X-API-Key": "key-alice"},
            files={"file": ("de_cv.txt", b"Python SQL Apache Spark Apache Airflow Kafka Data Engineer 4 years", "text/plain")},
        )
        assert up.status_code == 201
        rid = up.json()["id"]

        r_rec = client.post(
            "/api/v1/roadmap/analyze",
            headers={"X-API-Key": "key-alice"},
            json={"resume_id": rid},
        )
        assert r_rec.status_code == 201
        wf = r_rec.json()
        assert wf["input_source"] == "resume"
        assert len(wf["suggested_tracks"]) >= 4

        # Bob cannot select track or generate on Alice's workflow
        assert client.post(
            f"/api/v1/roadmap/workflow/{wf['id']}/select-track",
            headers={"X-API-Key": "key-bob"},
            json={"track_name": "Data Engineering"},
        ).status_code == 403

        client.delete(f"/api/v1/resumes/{rid}", headers={"X-API-Key": "key-alice"})


def test_langgraph_roadmap_conditional_routing():
    graph = build_roadmap_graph()
    # Stage 1: waiting_for_track_selection
    s1 = graph.invoke({"workflow_id": "wf-test", "stage": "waiting_for_track_selection", "original_job_title": "Data Engineer"})
    assert s1["workflow_status"] == "awaiting_track_selection"
    assert s1["selection_confirmed"] is False
    assert len(s1["suggested_tracks"]) >= 4

    # Stage 2: waiting_for_configuration
    s2 = graph.invoke({
        "workflow_id": "wf-test",
        "stage": "waiting_for_configuration",
        "selected_track": s1["suggested_tracks"][1],
        "selection_confirmed": True,
    })
    assert s2["workflow_status"] == "track_selected"

    # Stage 3: generating_roadmap
    s3 = graph.invoke({
        "workflow_id": "wf-test",
        "stage": "generating_roadmap",
        "selected_track": s1["suggested_tracks"][1],
        "selection_confirmed": True,
        "roadmap_config": {"skill_level": "intermediate", "hours_per_week": 10},
    })
    assert s3["workflow_status"] == "completed"
    assert s3["generated_roadmap"]["title"]
