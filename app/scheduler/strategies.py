"""The scheduling strategies FlowPilot understands.

Before this module existed, the list ``{"cars", "fifo", "round_robin"}`` was typed out
separately in the API layer and in the scheduler engine. Keeping it in one place means a new
strategy only has to be registered here (and implemented in ``engine._select_worker``).
"""

CARS = "cars"
FIFO = "fifo"
ROUND_ROBIN = "round_robin"
LEAST_LOADED = "least_loaded"  # added in FlowPilot

SUPPORTED_STRATEGIES: tuple[str, ...] = (CARS, FIFO, ROUND_ROBIN, LEAST_LOADED)
DEFAULT_STRATEGY = CARS

STRATEGY_LABELS: dict[str, str] = {
    CARS: "CARS (best-fit)",
    FIFO: "FIFO",
    ROUND_ROBIN: "Round Robin",
    LEAST_LOADED: "Least Loaded",
}


def is_supported(name: str) -> bool:
    return name in SUPPORTED_STRATEGIES
