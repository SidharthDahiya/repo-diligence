"""repo-diligence: Deterministic + grounded LLM technical due diligence for GitHub repos."""

from repo_diligence.models import (
    ArchitectureInspection,
    BusFactorMetrics,
    ComparisonEvidence,
    ComparisonSynthesis,
    EvidenceBundle,
    FailureModeIssue,
    HypeSubstanceMetrics,
    InvestorSynthesis,
    RepoMetadata,
    TruncationWarning,
    VelocityMetrics,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ArchitectureInspection",
    "BusFactorMetrics",
    "ComparisonEvidence",
    "ComparisonSynthesis",
    "EvidenceBundle",
    "FailureModeIssue",
    "HypeSubstanceMetrics",
    "InvestorSynthesis",
    "RepoMetadata",
    "TruncationWarning",
    "VelocityMetrics",
]
