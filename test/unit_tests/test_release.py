import subprocess
from unittest.mock import patch

import pytest

from bloom.commands.release import build_push_command
from bloom.commands.release import push_with_force_prompt
from bloom.commands.release import resolve_push_url
from bloom.commands.release import set_remote_url
from bloom.commands.release import should_persist_push_url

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


def test_resolve_push_url_no_urls():
    assert resolve_push_url() is None


def test_resolve_push_url_uses_track_url():
    assert resolve_push_url(
        release_repo_url='git@github.com:org/pkg-release.git',
    ) == 'git@github.com:org/pkg-release.git'


def test_resolve_push_url_override_url_ignores_track_url():
    assert resolve_push_url(
        release_repo_url=None,
        override_release_repository_url='https://github.com/org/pkg-release.git',
    ) == 'https://github.com/org/pkg-release.git'

    assert resolve_push_url(
        release_repo_url='git@github.com:org/pkg-release.git',
        override_release_repository_url='https://github.com/org/pkg-release.git',
    ) == 'https://github.com/org/pkg-release.git'


def test_resolve_push_url_override_push_url():
    override = 'git@github.com:org/override-release.git'

    assert resolve_push_url(
        release_repo_url=None,
        override_release_repository_push_url=override,
    ) == override

    assert resolve_push_url(
        release_repo_url=override,
        override_release_repository_push_url=override,
    ) == override

    assert resolve_push_url(
        release_repo_url='https://github.com/org/pkg-release.git',
        override_release_repository_url='https://github.com/org/ignored.git',
        override_release_repository_push_url=override,
    ) == override


def test_should_persist_push_url():
    assert should_persist_push_url() is False
    assert should_persist_push_url(None) is False
    assert should_persist_push_url('git@github.com:org/override-release.git') is True


def test_set_remote_url_succeeds():
    with patch('bloom.commands.release.subprocess.check_call') as mock_check_call:
        set_remote_url('git@github.com:org/pkg-release.git')

    mock_check_call.assert_called_once_with(
        ['git', 'remote', 'set-url', 'origin', 'git@github.com:org/pkg-release.git']
    )


def test_set_remote_url_exits_on_failure():
    with patch(
        'bloom.commands.release.subprocess.check_call',
        side_effect=subprocess.CalledProcessError(1, ['git', 'remote', 'set-url']),
    ):
        with pytest.raises(SystemExit) as exc_info:
            set_remote_url('git@github.com:org/pkg-release.git')

    assert 'Setting the remote url failed, exiting.' in str(exc_info.value)
