"""Importing this package registers every table on Base.metadata."""

from app.models.analysis import Analysis
from app.models.confirmation import Confirmation, ConfirmationMix, ConfirmationValue
from app.models.design import Design, DesignRun
from app.models.experiment import Batch, BatchMix, Experiment, ResponseValue, Specimen
from app.models.factor import Factor, FactorLevel
from app.models.optimization import Optimization
from app.models.project import Project

__all__ = [
    "Analysis",
    "Batch",
    "BatchMix",
    "Confirmation",
    "ConfirmationMix",
    "ConfirmationValue",
    "Design",
    "DesignRun",
    "Experiment",
    "Factor",
    "FactorLevel",
    "Optimization",
    "Project",
    "ResponseValue",
    "Specimen",
]
