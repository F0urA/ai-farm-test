"""Errors raised by the control plane. These are not model output."""


class FarmError(Exception):
    """Base class for expected control-plane failures."""


class IllegalTransition(FarmError):
    """The operator command is not valid for the current agent state."""


class PolicyDenied(FarmError):
    """A farm policy refused the action before any tool or model ran."""


class ToolDenied(FarmError):
    """A tool call is outside the agent permission or the workspace."""


class BudgetExceeded(FarmError):
    """A token or cost cap was already reached."""


class NotFound(FarmError):
    """The requested row does not exist."""


class Conflict(FarmError):
    """The request contradicts a row that is already in progress."""
