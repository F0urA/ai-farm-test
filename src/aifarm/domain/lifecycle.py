"""Desired state is what the operator asked for. Actual state is what the worker last did.

The orchestrator never enables an agent whose desired state is DISABLED.
A restart reconciles from desired state, so a disabled agent stays disabled.
"""

from aifarm.domain.enums import ActualState, Command, DesiredState, TaskEffect
from aifarm.domain.errors import IllegalTransition


class Transition:
    def __init__(
        self,
        desired: DesiredState,
        actual: ActualState,
        effect: TaskEffect = TaskEffect.NONE,
    ) -> None:
        self.desired = desired
        self.actual = actual
        self.effect = effect


def apply_command(desired: DesiredState, actual: ActualState, command: Command) -> Transition:
    desired = DesiredState(desired)
    actual = ActualState(actual)
    command = Command(command)

    if command is Command.ENABLE:
        return _enable(desired, actual)
    if command is Command.DISABLE:
        return _disable(desired, actual)
    if command is Command.PAUSE:
        return _pause(desired, actual)
    if command is Command.RESUME:
        return _resume(desired, actual)
    if command is Command.GRACEFUL_STOP:
        return _graceful(desired, actual)
    if command is Command.FORCE_STOP:
        return _force(desired, actual)
    raise IllegalTransition(f"unknown command {command}")


def boot_ok(actual: ActualState) -> ActualState:
    if ActualState(actual) is not ActualState.STARTING:
        raise IllegalTransition(f"cannot boot from {actual}")
    return ActualState.IDLE


def settle_after_task(desired: DesiredState, actual: ActualState) -> ActualState:
    """Map a busy actual state to the steady state that matches desired."""

    desired = DesiredState(desired)
    actual = ActualState(actual)
    if actual not in {ActualState.RUNNING, ActualState.STOPPING, ActualState.PAUSING}:
        return actual
    if desired is DesiredState.DISABLED:
        return ActualState.DISABLED
    if desired is DesiredState.PAUSED:
        return ActualState.PAUSED
    if desired is DesiredState.DRAINING:
        return ActualState.DRAINING
    return ActualState.IDLE


def reconcile_start(desired: DesiredState) -> ActualState:
    """Worker start. DISABLED stays off. IDLE must boot again before it can claim."""

    desired = DesiredState(desired)
    if desired is DesiredState.DISABLED:
        return ActualState.DISABLED
    if desired is DesiredState.PAUSED:
        return ActualState.PAUSED
    if desired is DesiredState.DRAINING:
        return ActualState.DRAINING
    return ActualState.STARTING


def _enable(desired: DesiredState, actual: ActualState) -> Transition:
    if actual in {ActualState.RUNNING, ActualState.PAUSING, ActualState.STOPPING}:
        raise IllegalTransition(f"cannot enable while {actual}")
    if actual is ActualState.PAUSED or desired is DesiredState.PAUSED:
        raise IllegalTransition("paused agent must be resumed, not enabled")
    if desired is DesiredState.IDLE and actual is ActualState.IDLE:
        return Transition(DesiredState.IDLE, ActualState.IDLE)
    if actual is ActualState.STARTING:
        return Transition(DesiredState.IDLE, ActualState.STARTING)
    if desired is DesiredState.DRAINING and actual is ActualState.DRAINING:
        return Transition(DesiredState.IDLE, ActualState.IDLE)
    if actual in {
        ActualState.DISABLED,
        ActualState.ERROR,
        ActualState.OFFLINE,
        ActualState.DRAINING,
        ActualState.IDLE,
    }:
        return Transition(DesiredState.IDLE, ActualState.STARTING)
    raise IllegalTransition(f"cannot enable from {actual}")


def _disable(desired: DesiredState, actual: ActualState) -> Transition:
    if actual in {ActualState.RUNNING, ActualState.PAUSING, ActualState.STOPPING}:
        return Transition(DesiredState.DISABLED, ActualState.STOPPING, TaskEffect.CANCEL)
    return Transition(DesiredState.DISABLED, ActualState.DISABLED)


def _pause(desired: DesiredState, actual: ActualState) -> Transition:
    if desired is DesiredState.DISABLED or actual is ActualState.DISABLED:
        raise IllegalTransition("disabled agent cannot be paused")
    if actual is ActualState.RUNNING:
        return Transition(DesiredState.PAUSED, ActualState.PAUSING, TaskEffect.PAUSE)
    if actual in {ActualState.IDLE, ActualState.DRAINING}:
        return Transition(DesiredState.PAUSED, ActualState.PAUSED)
    if actual is ActualState.PAUSED:
        return Transition(DesiredState.PAUSED, ActualState.PAUSED)
    if actual is ActualState.PAUSING:
        return Transition(DesiredState.PAUSED, ActualState.PAUSING, TaskEffect.PAUSE)
    raise IllegalTransition(f"cannot pause from {actual}")


def _resume(desired: DesiredState, actual: ActualState) -> Transition:
    if actual is ActualState.PAUSED:
        return Transition(DesiredState.IDLE, ActualState.IDLE)
    if actual is ActualState.PAUSING:
        return Transition(DesiredState.IDLE, ActualState.RUNNING)
    if desired is DesiredState.PAUSED and actual is ActualState.IDLE:
        return Transition(DesiredState.IDLE, ActualState.IDLE)
    raise IllegalTransition(f"cannot resume from {actual}")


def _graceful(desired: DesiredState, actual: ActualState) -> Transition:
    if desired is DesiredState.DISABLED or actual is ActualState.DISABLED:
        raise IllegalTransition("disabled agent cannot drain")
    if actual is ActualState.RUNNING:
        return Transition(DesiredState.DRAINING, ActualState.RUNNING)
    if actual in {ActualState.IDLE, ActualState.STARTING, ActualState.PAUSED, ActualState.DRAINING}:
        return Transition(DesiredState.DRAINING, ActualState.DRAINING)
    if actual is ActualState.PAUSING:
        return Transition(DesiredState.DRAINING, ActualState.PAUSING)
    raise IllegalTransition(f"cannot drain from {actual}")


def _force(desired: DesiredState, actual: ActualState) -> Transition:
    if actual in {ActualState.RUNNING, ActualState.PAUSING}:
        return Transition(desired, ActualState.STOPPING, TaskEffect.CANCEL)
    if actual is ActualState.STOPPING:
        return Transition(desired, ActualState.STOPPING, TaskEffect.CANCEL)
    if actual is ActualState.PAUSED:
        return Transition(desired, settle_after_task(desired, ActualState.STOPPING), TaskEffect.CANCEL)
    return Transition(desired, actual)
