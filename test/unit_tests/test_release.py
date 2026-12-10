import subprocess
from unittest.mock import patch

import pytest

from bloom.commands.release import build_push_command
from bloom.commands.release import push_with_force_prompt

from ..utils.common import bloom_answer


def test_build_push_command():
    assert build_push_command(['--all']) == ['git', 'push', '--all']
    assert build_push_command(['--all'], pretend=True) == ['git', 'push', '--all', '--dry-run']
    assert build_push_command(['--tags'], pretend=True, force=True) == [
        'git', 'push', '--tags', '--dry-run', '--force'
    ]


def test_push_with_force_prompt_succeeds_without_prompt():
    calls = []

    def pass_call(cmd):
        calls.append(cmd)

    with patch('bloom.commands.release.subprocess.check_call', side_effect=pass_call):
        with bloom_answer(bloom_answer.ASSERT_NO_QUESTION):
            push_with_force_prompt(['--all'], 'changes', pretend=True)

    assert calls == [['git', 'push', '--all', '--dry-run']]


def test_push_with_force_prompt_retries_with_force():
    calls = []

    def fail_then_pass(cmd):
        calls.append(cmd)
        if '--force' not in cmd:
            raise subprocess.CalledProcessError(1, cmd)

    with patch('bloom.commands.release.subprocess.check_call', side_effect=fail_then_pass):
        with bloom_answer(['y']):
            push_with_force_prompt(['--all'], 'changes', pretend=False)

    assert calls == [
        ['git', 'push', '--all'],
        ['git', 'push', '--all', '--force'],
    ]


def test_push_with_force_prompt_aborts_or_fails(capsys):
    with patch(
        'bloom.commands.release.subprocess.check_call',
        side_effect=subprocess.CalledProcessError(1, ['git', 'push', '--tags']),
    ):
        with bloom_answer(['n']):
            with pytest.raises(SystemExit) as exc_info:
                push_with_force_prompt(['--tags'], 'tags', pretend=False)
            err = capsys.readouterr().err
            assert (
                "Pushing tags failed, would you like to add '--force' to 'git push --tags'?"
                in err
            )
            assert "Pushing tags failed, exiting." in str(exc_info.value)

        with bloom_answer(['y']):
            with pytest.raises(SystemExit) as exc_info:
                push_with_force_prompt(['--tags'], 'tags', pretend=False)
            err = capsys.readouterr().err
            assert (
                "Pushing tags failed, would you like to add '--force' to 'git push --tags'?"
                in err
            )
            assert "Pushing tags failed, exiting." in str(exc_info.value)
