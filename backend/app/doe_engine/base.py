from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class DesignRequest:
    factors: list[dict[str, Any]]
    options: dict[str, Any] = field(default_factory=dict)
    random_seed: int | None = None
    # Limits on combinations of factors, see app.doe_engine.constraints.
    constraints: list[dict[str, Any]] = field(default_factory=list)

@dataclass
class DesignResult:
    method_id: str
    runs: list[dict[str, Any]]
    metadata: dict[str, Any] = field(default_factory=dict)

class DesignEngine(ABC):
    method_id: str

    @abstractmethod
    def generate(self, request: DesignRequest) -> DesignResult:
        """Generate a reproducible experimental design."""
        raise NotImplementedError
