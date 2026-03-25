"""Plain-line vs :post dispatch."""

from fediquake.commands import (
    execute_line,
    is_multiline_post_opener,
    is_multiline_reply_opener,
    parse_multiline_post_opener,
    run_command,
    split_post_visibility,
)
from fediquake.formatting import StatusFormatter
from fediquake.ids import IdRegistry


def test_split_post_visibility_prefix():
    assert split_post_visibility("hello") == (None, "hello")
    assert split_post_visibility("--unlisted hi") == ("unlisted", "hi")
    assert split_post_visibility("--private\nline2") == ("private", "line2")
    assert split_post_visibility("--PUBLIC x") == ("public", "x")
    assert split_post_visibility("--unlisted") == ("unlisted", "")
    assert split_post_visibility("--unlistedhello") == (None, "--unlistedhello")


def _minimal_status(sid: str, content: str) -> dict:
    return {
        "id": sid,
        "content": f"<p>{content}</p>",
        "reblog": None,
        "account": {"acct": "user@example.com", "display_name": "User"},
    }


def test_plain_line_does_not_post(capsys):
    calls: list[tuple[str, str | None, str | None]] = []

    class Client:
        def post_status(
            self,
            text: str,
            in_reply_to_id: str | None = None,
            visibility: str | None = None,
        ):
            calls.append((text, in_reply_to_id, visibility))
            return _minimal_status("99", text)

    session = type("S", (), {})()
    session.client = Client()
    session.ids = IdRegistry()
    session.formatter = StatusFormatter(colors=False)

    assert execute_line(session, "hello everyone") is True
    assert calls == []
    err = capsys.readouterr().out
    assert ":post" in err


def test_post_command_posts():
    calls: list[tuple[str, str | None, str | None]] = []

    class Client:
        def post_status(
            self,
            text: str,
            in_reply_to_id: str | None = None,
            visibility: str | None = None,
        ):
            calls.append((text, in_reply_to_id, visibility))
            return _minimal_status("100", text)

    session = type("S", (), {})()
    session.client = Client()
    session.ids = IdRegistry()
    session.formatter = StatusFormatter(colors=False)

    assert run_command(session, ":post hello world") is True
    assert calls == [("hello world", None, None)]

    calls.clear()
    assert run_command(session, ":post --unlisted quiet") is True
    assert calls == [("quiet", None, "unlisted")]


def test_multiline_reply_opener_detection():
    assert is_multiline_reply_opener(":reply $1") == ("$1", None)
    assert is_multiline_reply_opener(":r $2") == ("$2", None)
    assert is_multiline_reply_opener("  :reply  $3  ") == ("$3", None)
    assert is_multiline_reply_opener(":reply $1 --unlisted") == ("$1", "unlisted")
    assert is_multiline_reply_opener(":r $2 --private") == ("$2", "private")
    assert is_multiline_reply_opener("$5 --direct") == ("$5", "direct")
    assert is_multiline_reply_opener("$5 --unlisted hello") is None
    assert is_multiline_reply_opener(":reply $1 hi") is None
    assert is_multiline_reply_opener(":reply") is None
    assert is_multiline_reply_opener(":post $1") is None


def test_multiline_post_opener_detection():
    assert is_multiline_post_opener(":post") is True
    assert is_multiline_post_opener("  :post  ") is True
    assert is_multiline_post_opener(":toot") is True
    assert is_multiline_post_opener(":p") is True
    assert is_multiline_post_opener(":post hello") is False
    assert is_multiline_post_opener("hello") is False
    assert is_multiline_post_opener(":post --unlisted") is True
    assert is_multiline_post_opener(":post --unlistedextra") is False
    assert parse_multiline_post_opener(":post --private") == (True, "private")
    assert parse_multiline_post_opener(":toot --PUBLIC") == (True, "public")


def test_reply_command_single_line():
    calls: list[tuple[str, str | None, str | None]] = []

    class Client:
        def post_status(
            self,
            text: str,
            in_reply_to_id: str | None = None,
            visibility: str | None = None,
        ):
            calls.append((text, in_reply_to_id, visibility))
            return _minimal_status("102", text)

    session = type("S", (), {})()
    session.client = Client()
    session.ids = IdRegistry()
    session.formatter = StatusFormatter(colors=False)
    session.ids.register(_minimal_status("50", "parent"))

    assert run_command(session, ":reply $1 second line") is True
    assert calls == [("second line", "50", None)]

    calls.clear()
    assert run_command(session, ":reply $1 --private followers only") is True
    assert calls == [("followers only", "50", "private")]


def test_reply_line_still_posts():
    calls: list[tuple[str, str | None, str | None]] = []

    class Client:
        def post_status(
            self,
            text: str,
            in_reply_to_id: str | None = None,
            visibility: str | None = None,
        ):
            calls.append((text, in_reply_to_id, visibility))
            return _minimal_status("101", text)

    session = type("S", (), {})()
    session.client = Client()
    session.ids = IdRegistry()
    session.formatter = StatusFormatter(colors=False)
    session.ids.register(_minimal_status("50", "parent"))

    assert execute_line(session, "$1 a reply") is True
    assert calls == [("a reply", "50", None)]
