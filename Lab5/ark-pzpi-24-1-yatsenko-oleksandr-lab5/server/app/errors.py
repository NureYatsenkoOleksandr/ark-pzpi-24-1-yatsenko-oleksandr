class DomainError(Exception):
    """A broken business rule. The handler in main.py turns it into a JSON response."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def not_found(what: str) -> DomainError:
    return DomainError(404, "not_found", f"{what}: запис не знайдено")


def forbidden(message: str = "Недостатньо прав для цієї дії") -> DomainError:
    return DomainError(403, "forbidden", message)


def conflict(code: str, message: str) -> DomainError:
    return DomainError(409, code, message)


def invalid(code: str, message: str) -> DomainError:
    return DomainError(422, code, message)
