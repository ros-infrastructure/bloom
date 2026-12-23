from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.error import URLError

import pytest

from bloom.github import GitHubAuthException
from bloom.github import GithubException
from bloom.github import do_github_post_req


def test_github_exception_without_resp_omits_trailing_none():
    exc = GithubException("HTTP Error 422: Unprocessable Entity (https://api.github.com/repos/ros/rosdistro/pulls)")
    assert str(exc) == "HTTP Error 422: Unprocessable Entity (https://api.github.com/repos/ros/rosdistro/pulls)"


def test_github_exception_with_resp_includes_status_code():
    class FakeResp(object):
        def getcode(self):
            return 500

    exc = GithubException("Failed to create pull request", FakeResp())
    assert str(exc) == "Failed to create pull request: 500"


def test_do_github_post_req_includes_github_json_validation_details():
    payload = (
        b'{"message": "Validation Failed", '
        b'"errors": [{"resource": "PullRequest", "field": "body", "code": "custom", '
        b'"message": "body is too long (maximum is 65536 characters)"}]}'
    )
    http_err = HTTPError(
        "https://api.github.com/repos/ros/rosdistro/pulls",
        422,
        "Unprocessable Entity",
        hdrs=None,
        fp=BytesIO(payload),
    )

    with patch("bloom.github.urlopen", side_effect=http_err):
        with pytest.raises(GithubException) as exc_info:
            do_github_post_req("/repos/ros/rosdistro/pulls", data={"title": "t", "body": "b"})

    msg = str(exc_info.value)
    assert "422" in msg
    assert "Validation Failed" in msg
    assert "body is too long (maximum is 65536 characters)" in msg
    assert not msg.endswith(": None")


def test_do_github_post_req_handles_plain_text_or_empty_error_body():
    http_err = HTTPError(
        "https://api.github.com/repos/ros/rosdistro/pulls",
        502,
        "Bad Gateway",
        hdrs=None,
        fp=BytesIO(b"upstream timeout"),
    )

    with patch("bloom.github.urlopen", side_effect=http_err):
        with pytest.raises(GithubException) as exc_info:
            do_github_post_req("/repos/ros/rosdistro/pulls", data={"title": "t"})

    assert "upstream timeout" in str(exc_info.value)


def test_do_github_post_req_401_raises_auth_exception_with_detail():
    http_err = HTTPError(
        "https://api.github.com/user",
        401,
        "Unauthorized",
        hdrs=None,
        fp=BytesIO(b'{"message": "Bad credentials"}'),
    )

    with patch("bloom.github.urlopen", side_effect=http_err):
        with pytest.raises(GitHubAuthException) as exc_info:
            do_github_post_req("/user")

    msg = str(exc_info.value)
    assert "Bad credentials" in msg
    assert not msg.endswith(": None")


def test_do_github_post_req_url_error_omits_trailing_none():
    with patch("bloom.github.urlopen", side_effect=URLError("dns lookup failed")):
        with pytest.raises(GithubException) as exc_info:
            do_github_post_req("/repos/ros/rosdistro/pulls", data={"title": "t"})

    assert "dns lookup failed" in str(exc_info.value)
    assert not str(exc_info.value).endswith(": None")
