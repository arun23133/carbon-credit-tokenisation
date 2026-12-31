"""Typed errors. Callers (API/CLI) map these to status codes / exit codes."""
class CarbonError(Exception):
    code = "carbon_error"; http_status = 400
class ValidationError(CarbonError):
    code = "validation_error"; http_status = 422
class NotFoundError(CarbonError):
    code = "not_found"; http_status = 404
class ConflictError(CarbonError):
    code = "conflict"; http_status = 409
class ComplianceError(CarbonError):
    code = "compliance_error"; http_status = 403
class InsufficientBalanceError(CarbonError):
    code = "insufficient_balance"; http_status = 409
