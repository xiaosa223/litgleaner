"""Paper identity review operations."""

from typing import Protocol

from litgleaner.domain.identity import (
    ExistingPaper,
    MergeCandidateStatus,
    MergeDecision,
    PaperMergeCandidate,
)


class PaperIdentityRepo(Protocol):
    def find_merge_neighbors(self, key: str, *, fuzzy: bool) -> tuple[ExistingPaper, ...]: ...
    def add_merge_candidate(self, candidate: PaperMergeCandidate) -> bool: ...
    def list_merge_candidates(
        self, *, status: MergeCandidateStatus | None = "pending"
    ) -> tuple[PaperMergeCandidate, ...]: ...
    def decide_merge_candidate(
        self, candidate_id: str, decision: MergeDecision, now: str
    ) -> PaperMergeCandidate | None: ...
    def undo_merge_candidate(self, candidate_id: str, now: str) -> PaperMergeCandidate | None: ...
