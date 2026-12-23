from contextlib import ExitStack
import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bloom.commands.release import GITHUB_PR_BODY_MAX_LENGTH
from bloom.commands.release import build_push_command
from bloom.commands.release import open_pull_request
from bloom.commands.release import push_with_force_prompt
from bloom.commands.release import truncate_pull_request_body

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


def test_truncate_pull_request_body_leaves_short_body_unchanged():
    header = "Header line\n"
    changelog = "\n## pkg_a\n\n```\n- fix bug\n```\n"
    body, truncated = truncate_pull_request_body(header, changelog, max_length=500)
    assert truncated is False
    assert body == header + changelog


def test_truncate_pull_request_body_closes_fence_and_respects_limit():
    header = "Increasing version of repo to 1.0.0-1\n"
    lines = "\n".join("- change item {0}".format(i) for i in range(1000))
    changelog = "\n## pkg_a\n\n```\n{0}\n```\n".format(lines)

    body, truncated = truncate_pull_request_body(header, changelog, max_length=400)

    assert truncated is True
    assert len(body) <= 400
    assert body.startswith(header)
    assert "changelog truncated" in body
    fence_lines = [line for line in body.splitlines() if line.strip() == "```"]
    assert len(fence_lines) % 2 == 0


def test_truncate_pull_request_body_drops_trailing_empty_fence():
    header = "H\n"
    changelog = "\n## pkg_a\n\n```\n- entry\n```\n\n## pkg_b\n\n```\n" + ("x" * 200) + "\n```\n"
    prefix_to_empty_fence = "\n## pkg_a\n\n```\n- entry\n```\n\n## pkg_b\n\n```\n"
    notice_len = len("\n... (changelog truncated to fit GitHub's 100 character pull request body limit)\n")
    # Pick a limit right where raw budget ends right after pkg_b's opening fence
    limit = len(header) + len(prefix_to_empty_fence) + notice_len + len("\n```\n")
    assert len(str(limit)) == 3  # keep notice_len exact
    body, truncated = truncate_pull_request_body(header, changelog, max_length=limit)

    assert truncated is True
    assert len(body) <= limit
    assert "## pkg_b" not in body
    fence_lines = [line for line in body.splitlines() if line.strip() == "```"]
    assert len(fence_lines) == 2


def test_truncate_pull_request_body_handles_tiny_limits_and_single_long_line():
    header = "Header\n"
    changelog = "\n## pkg_a\n\n```\n" + ("x" * 500) + "\n```\n"
    body, truncated = truncate_pull_request_body(header, changelog, max_length=150)

    assert truncated is True
    assert len(body) <= 150
    assert body.startswith(header)

    tiny_body, tiny_truncated = truncate_pull_request_body(header, changelog, max_length=4)
    assert tiny_truncated is True
    assert tiny_body == "Head"


def test_open_pull_request_truncates_oversized_changelog_before_github_call(tmp_path, monkeypatch):
    (tmp_path / "rosdistro" / "jazzy").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    fake_release_repo = SimpleNamespace(version="2.18.0-1", url="https://github.com/org/repo-release.git")
    fake_distro_entry = SimpleNamespace(release_repository=fake_release_repo)
    fake_distro = SimpleNamespace(repositories={"mavros": fake_distro_entry})

    huge_changelog = "\n## mavros\n\n```\n" + ("\n".join("- line {0:05d}".format(i) for i in range(6000))) + "\n```\n"
    assert len(huge_changelog) > GITHUB_PR_BODY_MAX_LENGTH

    fake_gh = MagicMock()
    fake_gh.username = "testuser"
    fake_gh.token = "tok"
    fake_gh.get_repo.return_value = {
        "name": "rosdistro",
        "full_name": "testuser/rosdistro",
        "fork": True,
        "source": {"full_name": "ros/rosdistro"},
    }
    fake_gh.create_pull_request.return_value = "https://github.com/ros/rosdistro/pull/1"

    patches = [
        patch("bloom.commands.release.get_distribution_file", return_value=fake_distro),
        patch("bloom.commands.release.generate_ros_distro_diff", return_value=fake_distro),
        patch("bloom.commands.release.yaml_from_distribution_file", return_value="repositories: {}\n"),
        patch(
            "bloom.commands.release.get_distribution_file_url",
            return_value="https://raw.githubusercontent.com/ros/rosdistro/master/jazzy/distribution.yaml",
        ),
        patch(
            "bloom.commands.release.get_repo_info",
            return_value={
                "server": "github.com",
                "org": "ros",
                "repo": "rosdistro",
                "branch": "master",
                "path": "jazzy/distribution.yaml",
            },
        ),
        patch("bloom.commands.release.get_rosdistro_index_original_branch", return_value=None),
        patch(
            "bloom.commands.release.get_tracks_dict_raw",
            return_value={"tracks": {"jazzy": {"vcs_uri": "https://github.com/org/mavros.git"}}},
        ),
        patch("bloom.commands.release.generate_release_tag", return_value="release/jazzy/{package}/2.18.0-1"),
        patch("bloom.commands.release.get_changelog_summary", return_value=huge_changelog),
        patch("bloom.commands.release.get_github_interface", return_value=fake_gh),
        patch("bloom.commands.release.get_rosdistro_index_commit", return_value=None),
        patch("bloom.commands.release.subprocess.check_call"),
        patch("bloom.util.check_output", return_value=""),
        patch(
            "bloom.commands.release.temporary_directory",
            return_value=MagicMock(__enter__=lambda s: str(tmp_path), __exit__=lambda *a: False),
        ),
    ]
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        pr_url = open_pull_request(
            "jazzy", "mavros", "jazzy", interactive=False, override_release_repository_url=None
        )

    assert pr_url == "https://github.com/ros/rosdistro/pull/1"
    sent_body = fake_gh.create_pull_request.call_args[0][6]
    assert len(sent_body) <= GITHUB_PR_BODY_MAX_LENGTH
    assert "changelog truncated" in sent_body
