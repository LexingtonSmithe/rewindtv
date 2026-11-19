"""`publish` (owner, 16 Nov 2026): site, schedule and vhs-schedule rebuilt in that order, then deployed; stopped at the
first that fails, before any deploy; and files still waiting for `loudness` named first."""
import pytest

from rewind import cli


def steps(done, fail_at=None):
    def step(name):
        def run():
            if name == fail_at:
                raise RuntimeError(f"{name} failed")
            done.append(name)
        return name, run
    return [step("site"), step("schedule"), step("vhs-schedule")]


def test_it_rebuilds_in_order_then_deploys(f2):
    done = []
    cli.publish(steps=steps(done), deployer=lambda: done.append("deploy"))
    assert done == ["site", "schedule", "vhs-schedule", "deploy"]


def test_a_failed_step_stops_it_before_anything_is_deployed(f2):
    done = []
    with pytest.raises(RuntimeError, match="schedule failed"):
        cli.publish(steps=steps(done, fail_at="schedule"), deployer=lambda: done.append("deploy"))
    assert done == ["site"]


def test_no_deploy_rebuilds_only(f2):
    done = []
    cli.publish(deploy=False, steps=steps(done), deployer=lambda: done.append("deploy"))
    assert done == ["site", "schedule", "vhs-schedule"]


def test_files_waiting_for_loudness_are_named_first(f2, capsys):
    f2.file("up", "a.mp4", duration=1800.0)   # (a new file: not measured yet)
    cli.publish(deploy=False, steps=[])
    assert "1 files haven't been measured by `loudness`" in capsys.readouterr().err


def test_the_command_line_takes_publish():
    import argparse
    from unittest import mock
    with mock.patch.object(cli, "publish") as run:
        cli.run_command(argparse.Namespace(cmd="publish", no_deploy=True))
    run.assert_called_once_with(deploy=False)
