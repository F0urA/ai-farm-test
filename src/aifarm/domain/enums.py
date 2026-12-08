"""States and commands that the control plane owns. Models do not set these."""

from enum import StrEnum


class DesiredState(StrEnum):
    DISABLED = "DISABLED"
    IDLE = "IDLE"
    PAUSED = "PAUSED"
    DRAINING = "DRAINING"


class ActualState(StrEnum):
    DISABLED = "DISABLED"
    STARTING = "STARTING"
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PAUSING = "PAUSING"
    PAUSED = "PAUSED"
    DRAINING = "DRAINING"
    STOPPING = "STOPPING"
    ERROR = "ERROR"
    OFFLINE = "OFFLINE"


class Command(StrEnum):
    ENABLE = "enable"
    DISABLE = "disable"
    PAUSE = "pause"
    RESUME = "resume"
    GRACEFUL_STOP = "graceful_stop"
    FORCE_STOP = "force_stop"


class TaskStatus(StrEnum):
    PENDING = "pending"
    AWAITING_APPROVAL = "awaiting_approval"
    CLAIMED = "claimed"
    RUNNING = "running"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class Autonomy(StrEnum):
    ADVISORY = "advisory"
    ASSISTED = "assisted"
    SUPERVISED = "supervised"


class FindingStatus(StrEnum):
    HYPOTHESIS = "hypothesis"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class PatchStatus(StrEnum):
    DRAFT = "draft"
    VALIDATED = "validated"
    REJECTED = "rejected"


class TaskEffect(StrEnum):
    NONE = "none"
    CANCEL = "cancel"
    PAUSE = "pause"


AUTONOMY_RANK = {
    Autonomy.ADVISORY: 0,
    Autonomy.ASSISTED: 1,
    Autonomy.SUPERVISED: 2,
}

TERMINAL_TASK_STATUSES = {
    TaskStatus.SUCCEEDED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
    TaskStatus.INTERRUPTED,
}
