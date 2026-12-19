"""Request-validation tests for the Pydantic schemas (no database needed)."""

import pytest
from pydantic import ValidationError

from app.schemas import BatchCreate, WorkerRegistration


def _batch(**overrides):
    body = {"name": "demo", "candidates": [{"name": "c1", "parameters": {}}]}
    body.update(overrides)
    return BatchCreate(**body)


def test_scheduler_is_normalised_to_lower_case():
    assert _batch(scheduler="  LEAST_Loaded ").scheduler == "least_loaded"
    assert _batch().scheduler is None


def test_unknown_scheduler_error_lists_the_valid_choices():
    with pytest.raises(ValidationError) as error:
        _batch(scheduler="random")
    message = str(error.value)
    assert "least_loaded" in message and "round_robin" in message


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_batch_and_candidate_names_are_rejected(name):
    with pytest.raises(ValidationError):
        _batch(name=name)
    with pytest.raises(ValidationError):
        _batch(candidates=[{"name": name}])


def test_names_are_stripped():
    assert _batch(name="  demo  ").name == "demo"


@pytest.mark.parametrize(
    "parameters, expected",
    [
        ({"adapters": ["ngspice"]}, "must be an object"),
        ({"adapters": {"circut": "ngspice"}}, "unknown stage"),
        ({"adapters": {"circuit": "spice3"}}, "Unsupported adapter"),
        ({"licenses": "ngspice"}, "must be an object"),
        ({"licenses": {"em": ""}}, "non-empty string"),
        ({"licenses": {"emm": "openems"}}, "unknown stage"),
        ({"scripts": ["x.py"]}, "must be an object"),
    ],
)
def test_malformed_candidate_parameters_are_rejected_with_a_clear_message(parameters, expected):
    with pytest.raises(ValidationError) as error:
        _batch(candidates=[{"name": "c1", "parameters": parameters}])
    assert expected in str(error.value)


def test_valid_adapter_and_license_maps_are_accepted():
    batch = _batch(
        candidates=[
            {
                "name": "c1",
                "parameters": {
                    "adapters": {"circuit": "ngspice", "em": "openems"},
                    "licenses": {"em": "openems", "circuit": None},
                    "scripts": {"openems": "microstrip.py"},
                    "resistance_ohm": 1000,
                },
            }
        ]
    )
    assert batch.candidates[0].parameters["adapters"]["circuit"] == "ngspice"


def test_worker_must_advertise_at_least_one_non_blank_tool():
    base = {"id": "w1", "cpu_capacity": 2, "memory_mb": 1024}
    assert WorkerRegistration(**base).tools == ["synthetic"]
    with pytest.raises(ValidationError):
        WorkerRegistration(**base, tools=[])
    with pytest.raises(ValidationError):
        WorkerRegistration(**base, tools=["synthetic", "  "])
    assert WorkerRegistration(**base, tools=[" ngspice "]).tools == ["ngspice"]
