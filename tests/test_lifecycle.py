from aifarm.domain.enums import ActualState, Command, DesiredState
from aifarm.domain.errors import IllegalTransition
from aifarm.domain.lifecycle import apply_command, boot_ok, reconcile_start, settle_after_task
import pytest


def test_enable_disabled_agent_boots_and_does_not_start_work_by_itself():
    transition = apply_command(DesiredState.DISABLED, ActualState.DISABLED, Command.ENABLE)
    assert transition.desired is DesiredState.IDLE
    assert transition.actual is ActualState.STARTING
    assert boot_ok(ActualState.STARTING) is ActualState.IDLE


def test_disable_is_sticky_across_restart():
    assert reconcile_start(DesiredState.DISABLED) is ActualState.DISABLED


def test_restart_of_idle_desired_must_boot_again():
    assert reconcile_start(DesiredState.IDLE) is ActualState.STARTING


def test_disable_running_agent_cancels():
    transition = apply_command(DesiredState.IDLE, ActualState.RUNNING, Command.DISABLE)
    assert transition.desired is DesiredState.DISABLED
    assert transition.actual is ActualState.STOPPING
    assert transition.effect.value == "cancel"
    assert settle_after_task(DesiredState.DISABLED, ActualState.STOPPING) is ActualState.DISABLED


def test_pause_and_resume():
    paused = apply_command(DesiredState.IDLE, ActualState.RUNNING, Command.PAUSE)
    assert paused.actual is ActualState.PAUSING
    assert settle_after_task(DesiredState.PAUSED, ActualState.PAUSING) is ActualState.PAUSED
    resumed = apply_command(DesiredState.PAUSED, ActualState.PAUSED, Command.RESUME)
    assert resumed.desired is DesiredState.IDLE
    assert resumed.actual is ActualState.IDLE


def test_graceful_stop_keeps_the_current_task():
    transition = apply_command(DesiredState.IDLE, ActualState.RUNNING, Command.GRACEFUL_STOP)
    assert transition.desired is DesiredState.DRAINING
    assert transition.actual is ActualState.RUNNING
    assert transition.effect.value == "none"
    assert settle_after_task(DesiredState.DRAINING, ActualState.RUNNING) is ActualState.DRAINING


def test_force_stop_cancels_without_disabling():
    transition = apply_command(DesiredState.IDLE, ActualState.RUNNING, Command.FORCE_STOP)
    assert transition.desired is DesiredState.IDLE
    assert transition.effect.value == "cancel"
    assert settle_after_task(DesiredState.IDLE, ActualState.STOPPING) is ActualState.IDLE


def test_cannot_enable_a_running_agent():
    with pytest.raises(IllegalTransition):
        apply_command(DesiredState.DISABLED, ActualState.RUNNING, Command.ENABLE)
