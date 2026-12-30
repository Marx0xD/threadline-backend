class IndexingRetrievalError(Exception):
    """Base exception for the indexing/retrieval feature."""


class IndexedDocumentError(IndexingRetrievalError):
    """Base exception for indexed document operations."""


class IndexedDocumentPersistenceError(IndexedDocumentError):
    """Raised when an indexed document database operation fails."""


class IndexedDocumentConflictError(IndexedDocumentError):
    """Raised when an indexed document violates an identity constraint."""


class IndexingJobError(IndexingRetrievalError):
    """Base exception for indexing job operations."""


class IndexingJobPersistenceError(IndexingJobError):
    """Raised when an indexing job database operation fails."""


class IndexingJobConflictError(IndexingJobError):
    """Raised when an indexing job violates a database constraint."""
class EmbeddingInputTooLargeError(IndexingJobError):
    """Raised when token size exceeds emedding model token limit , used to avoid truncation"""