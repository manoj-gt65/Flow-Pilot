import pytest

from app.scheduler.status import summarize_batch


@pytest.mark.parametrize(
    "states, status, progress",
    [
        ([], "EMPTY", 0.0),
        (["PENDING", "PENDING", "PENDING"], "QUEUED", 0.0),
        (["READY", "PENDING"], "QUEUED", 0.0),
        (["SCHEDULED", "PENDING"], "RUNNING", 0.0),
        (["RETRYING", "PENDING"], "RUNNING", 0.0),
        (["SUCCEEDED", "READY", "PENDING", "PENDING", "PENDING"], "RUNNING", 20.0),
        (["SUCCEEDED"] * 5, "SUCCEEDED", 100.0),
        (["SUCCEEDED", "FAILED", "CANCELLED"], "FAILED", 100.0),
        (["SUCCEEDED", "CANCELLED", "CANCELLED"], "PARTIAL", 100.0),
        (["CANCELLED", "CANCELLED"], "CANCELLED", 100.0),
        # a failure is only reported as the final status once nothing else is left to do
        (["FAILED", "RUNNING"], "RUNNING", 50.0),
        (["succeeded", "running", "pending"], "RUNNING", 33.3),
    ],
)
def test_batch_status_and_progress(states, status, progress):
    result = summarize_batch(states)
    assert result.status == status
    assert result.progress_percent == progress
    assert result.total_tasks == len(states)
