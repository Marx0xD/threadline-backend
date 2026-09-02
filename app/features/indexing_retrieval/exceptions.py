class IndexingRetrievalError(Exception):
    """Base exception for the indexing/retrieval feature."""


class IndexedDocumentError(IndexingRetrievalError):
    """Base exception for indexed document operations."""


class IndexedDocumentPersistenceError(IndexedDocumentError):
    """Raised when an indexed document database operation fails."""


class IndexedDocumentConflictError(IndexedDocumentError):
    """Raised when an indexed document violates an identity constraint."""
