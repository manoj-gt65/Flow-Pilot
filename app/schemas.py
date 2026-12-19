from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.scheduler.strategies import SUPPORTED_STRATEGIES

# The five stages every candidate goes through (see create_batch in app/main.py).
STAGE_NAMES = ("screen", "circuit", "em", "extraction", "evaluation")
KNOWN_ADAPTERS = ("synthetic", "ngspice", "openems")

# A string with surrounding spaces removed that must still contain something.
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _check_stage_keys(value: dict[str, Any], field_name: str) -> None:
    unknown = sorted(set(value) - set(STAGE_NAMES))
    if unknown:
        raise ValueError(
            f"parameters.{field_name} has unknown stage(s) {', '.join(unknown)}; "
            f"valid stages are {', '.join(STAGE_NAMES)}"
        )


class CandidateInput(BaseModel):
    name: NonBlank
    parameters: dict[str, Any] = Field(default_factory=dict)

    @field_validator("parameters")
    @classmethod
    def _check_parameters(cls, parameters: dict[str, Any]) -> dict[str, Any]:
        """Catch malformed adapter/license maps here instead of failing later with a 500."""
        adapters = parameters.get("adapters")
        if adapters is not None:
            if not isinstance(adapters, dict):
                raise ValueError(
                    "parameters.adapters must be an object like {'circuit': 'ngspice'}"
                )
            _check_stage_keys(adapters, "adapters")
            for stage, adapter in adapters.items():
                if adapter not in KNOWN_ADAPTERS:
                    raise ValueError(
                        f"Unsupported adapter {adapter!r} for stage {stage!r}; "
                        f"choose one of {', '.join(KNOWN_ADAPTERS)}"
                    )
        licenses = parameters.get("licenses")
        if licenses is not None:
            if not isinstance(licenses, dict):
                raise ValueError("parameters.licenses must be an object like {'em': 'openems'}")
            _check_stage_keys(licenses, "licenses")
            for stage, name in licenses.items():
                if name is not None and (not isinstance(name, str) or not name.strip()):
                    raise ValueError(f"License for stage {stage!r} must be a non-empty string")
        scripts = parameters.get("scripts")
        if scripts is not None and not isinstance(scripts, dict):
            raise ValueError("parameters.scripts must be an object like {'openems': 'x.py'}")
        return parameters


class BatchCreate(BaseModel):
    name: NonBlank
    candidates: list[CandidateInput] = Field(min_length=1, max_length=1000)
    scheduler: str | None = Field(
        default=None,
        description=f"Scheduling strategy. One of: {', '.join(SUPPORTED_STRATEGIES)}. "
        "Defaults to the server setting.",
    )
    pruning_enabled: bool = False
    pruning_threshold: float = Field(default=0.25, ge=0, le=1)
    synthetic_duration_seconds: float = Field(default=0.03, ge=0, le=3600)
    fail_first_attempts: int = Field(default=0, ge=0, le=20)

    @field_validator("scheduler")
    @classmethod
    def _check_scheduler(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized not in SUPPORTED_STRATEGIES:
            raise ValueError(f"scheduler must be one of: {', '.join(SUPPORTED_STRATEGIES)}")
        return normalized


class WorkerRegistration(BaseModel):
    id: NonBlank
    cpu_capacity: float = Field(gt=0)
    memory_mb: int = Field(gt=0)
    tools: list[str] = Field(default_factory=lambda: ["synthetic"], min_length=1)
    max_concurrency: int = Field(default=1, gt=0, le=256)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("tools")
    @classmethod
    def _check_tools(cls, tools: list[str]) -> list[str]:
        cleaned = [tool.strip() for tool in tools]
        if any(not tool for tool in cleaned):
            raise ValueError("tool names must not be blank")
        return cleaned


class WorkerHeartbeat(BaseModel):
    healthy: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)
