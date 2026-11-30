from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_release3_datasets_experiments_statistics_and_persistence(
    client: TestClient, test_settings: Settings
) -> None:
    proj_id = client.post(
        "/api/projects",
        json={"name": "Crop Vision Studio", "research_objective": "Benchmark field robustness"},
    ).json()["id"]

    csv_bytes = (
        "sample_id,accuracy,latency_ms,split\n"
        "img_1,0.91,18.2,val\n"
        "img_2,0.93,17.8,val\n"
        "img_3,,19.1,test\n"
        "img_4,0.89,18.5,test\n"
        "img_5,0.95,17.4,test\n"
    ).encode("utf-8")
    ds_res = client.post(
        f"/api/projects/{proj_id}/datasets",
        files={"file": ("field_eval.csv", csv_bytes, "text/csv")},
        data={
            "name": "FieldPlant Eval v1",
            "source_url": "https://example.org/fieldplant",
            "license": "CC-BY-4.0",
        },
    )
    assert ds_res.status_code == 201
    ds = ds_res.json()
    assert ds["row_count"] == 5
    assert ds["column_count"] == 4
    acc_col = next(c for c in ds["schema_columns"] if c["name"] == "accuracy")
    assert acc_col["inferred_type"] == "numeric"
    assert acc_col["missing_count"] == 1
    assert acc_col["non_null_count"] == 4

    # Paginated rows inspection does not dump everything at once
    page1 = client.get(f"/api/datasets/{ds['id']}/rows?offset=0&limit=2")
    assert page1.status_code == 200
    assert len(page1.json()["rows"]) == 2
    assert page1.json()["total_rows"] == 5

    # Planned experiment cannot pretend to be completed without recorded runs
    exp_res = client.post(
        f"/api/projects/{proj_id}/experiments",
        json={
            "name": "ResNet-50 vs MobileNetV3",
            "hypothesis": "Field augmentation improves validation F1 by >= 5%.",
            "objective": "Measure field generalization.",
            "dataset_id": ds["id"],
            "configuration": {"lr": 0.001, "epochs": 20},
            "code_version": "git:abc1234",
        },
    )
    assert exp_res.status_code == 201
    exp = exp_res.json()
    assert exp["status"] == "planned"
    assert exp["has_executed_runs"] is False

    bad_patch = client.patch(f"/api/experiments/{exp['id']}", json={"status": "completed"})
    assert bad_patch.status_code == 409

    # Record baseline run and treatment run with metrics & artifact
    run_a = client.post(
        f"/api/experiments/{exp['id']}/runs",
        json={
            "execution_provider": "external_pytorch",
            "status": "completed",
            "notes": "Baseline lab weights",
            "metrics": [
                {"metric_name": "accuracy", "metric_value": 0.72, "step": 1},
                {"metric_name": "accuracy", "metric_value": 0.74, "step": 2},
                {"metric_name": "accuracy", "metric_value": 0.73, "step": 3},
                {"metric_name": "loss", "metric_value": 0.65, "step": 1},
                {"metric_name": "loss", "metric_value": 0.58, "step": 2},
                {"metric_name": "loss", "metric_value": 0.61, "step": 3},
            ],
        },
    )
    assert run_a.status_code == 201
    run_a_id = run_a.json()["id"]
    assert run_a.json()["is_externally_recorded"] is True

    run_b = client.post(
        f"/api/experiments/{exp['id']}/runs",
        json={
            "execution_provider": "external_pytorch",
            "status": "completed",
            "notes": "Field-augmented MobileNetV3",
            "metrics": [
                {"metric_name": "accuracy", "metric_value": 0.90, "step": 1},
                {"metric_name": "accuracy", "metric_value": 0.92, "step": 2},
                {"metric_name": "accuracy", "metric_value": 0.91, "step": 3},
            ],
        },
    )
    assert run_b.status_code == 201
    run_b_id = run_b.json()["id"]

    art_res = client.post(
        f"/api/runs/{run_b_id}/artifacts",
        files={"file": ("confusion_matrix.txt", b"tp=91\tfp=4\n", "text/plain")},
        data={"kind": "predictions"},
    )
    assert art_res.status_code == 201
    art_id = art_res.json()["id"]
    dl = client.get(f"/api/artifacts/{art_id}/download")
    assert dl.status_code == 200
    assert b"tp=91" in dl.content

    # Results summary & statistical tests
    summary = client.get(f"/api/projects/{proj_id}/results/summary")
    assert summary.status_code == 200
    assert set(summary.json()["metric_names"]) == {"accuracy", "loss"}

    welch = client.post(
        f"/api/projects/{proj_id}/results/analyze",
        json={
            "test_type": "welch_t",
            "metric_name": "accuracy",
            "group_a_run_ids": [run_b_id],
            "group_b_run_ids": [run_a_id],
        },
    )
    assert welch.status_code == 200
    wdata = welch.json()
    assert wdata["statistics"]["p_value"] < 0.001
    assert wdata["statistics"]["mean_diff"] > 0.17

    corr = client.post(
        f"/api/projects/{proj_id}/results/analyze",
        json={
            "test_type": "pearson_correlation",
            "metric_name": "accuracy",
            "secondary_metric_name": "loss",
            "group_a_run_ids": [run_a_id],
        },
    )
    assert corr.status_code == 200
    assert corr.json()["statistics"]["r"] < -0.9

    # Save finding linked to experiment & dataset and export as project note
    finding = client.post(
        f"/api/projects/{proj_id}/findings",
        json={
            "experiment_id": exp["id"],
            "run_ids": [run_a_id, run_b_id],
            "title": "Field augmentation improves accuracy by +18pp",
            "summary": "MobileNetV3 field-augmented run reached mean 0.91 vs 0.73 baseline.",
            "assumptions": "Step measurements represent independent validation folds.",
            "limitations": "Small n=3 steps per run.",
            "statistical_test": wdata,
            "save_as_note": True,
        },
    )
    assert finding.status_code == 201
    fdata = finding.json()
    assert fdata["experiment_id"] == exp["id"]
    assert fdata["dataset_id"] == ds["id"]

    notes = client.get(f"/api/projects/{proj_id}/notes").json()["items"]
    assert any("Field augmentation improves accuracy" in n["title"] for n in notes)

    # Verify persistence across restart
    app2 = create_app(test_settings)
    with TestClient(app2) as c2:
        assert c2.get(f"/api/projects/{proj_id}/datasets").json()["total"] == 1
        assert c2.get(f"/api/projects/{proj_id}/experiments").json()["total"] == 1
        assert c2.get(f"/api/projects/{proj_id}/findings").json()["total"] == 1

    # Non-finite metric values are rejected cleanly by schema validation
    import pytest
    from pydantic import ValidationError
    from app.schemas.release3 import ExperimentMetricPointInput

    with pytest.raises(ValidationError):
        ExperimentMetricPointInput(metric_name="accuracy", metric_value=float("nan"), step=4)
    with pytest.raises(ValidationError):
        ExperimentMetricPointInput(metric_name="accuracy", metric_value=float("inf"), step=4)

    # Validate statistical CDF accuracy against textbook Student's t critical value
    from app.services.statistics import student_t_critical_95, student_t_two_sided_p

    assert abs(student_t_critical_95(10.0) - 2.228139) < 1e-4
    assert abs(student_t_two_sided_p(2.22813885196, 10.0) - 0.05) < 1e-5
