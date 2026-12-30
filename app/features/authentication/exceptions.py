class KeycloakServiceError(RuntimeError):
    """Base error for safe-to-translate Keycloak failures."""


class KeycloakAuthenticationError(KeycloakServiceError):
    """The administrative client could not authenticate."""


class KeycloakUnavailableError(KeycloakServiceError):
    """Keycloak could not be reached before the configured timeout."""


class KeycloakUnexpectedResponseError(KeycloakServiceError):
    """Keycloak returned a response outside the expected contract."""


class KeycloakDuplicateUserError(KeycloakServiceError):
    """Keycloak rejected a user because a unique identity already exists."""


class KeycloakUserLocationError(KeycloakUnexpectedResponseError):
    """A successful create response did not identify the created user."""


class InvalidKeycloakSessionError(KeycloakServiceError):
    """The supplied Keycloak refresh token is invalid or expired."""


class UserPersistenceError(RuntimeError):
    """A local identity could not be resolved or persisted."""


class InvalidKeycloakSubjectError(ValueError):
    """A verified token contained a subject outside Threadline's contract."""


class RegistrationError(RuntimeError):
    """Base registration orchestration error."""


class DuplicateRegistrationError(RegistrationError):
    """The requested username or email belongs to an existing account."""


class RegistrationDatabaseError(RegistrationError):
    """Local persistence failed and the registration was compensated."""


class RegistrationRecoveryRequiredError(RegistrationError):
    """Registration was interrupted and must be retried for recovery."""


class ActivationEmailError(RegistrationError):
    """The identity exists but its activation email was not dispatched."""
