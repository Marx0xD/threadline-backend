class LLMInvalidResponseError(Exception):
    """Raised when the LLM provider sends an unexpected response."""


class LLMAuthenticationError(Exception):
    """Raised when the LLM provider rejects configured credentials."""


class LLMRateLimitError(Exception):
    """Raised when the LLM provider rate limit is exceeded."""


class LLMRequestError(Exception):
    """Raised when the LLM provider request fails."""


class LLMTimeoutError(Exception):
    """Raised when the LLM provider request times out."""
