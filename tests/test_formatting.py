from fediquake.formatting import (
    StatusFormatter,
    media_attachment_note,
    plain_from_status_html,
    strip_html,
    visibility_badge,
)


def test_strip_html():
    assert strip_html("<p>Hello &amp; world</p>") == "Hello & world"


def test_plain_from_status_html_paragraphs():
    html = "<p>Line one</p><p>Line two</p>"
    assert plain_from_status_html(html) == "Line one\nLine two"


def test_plain_from_status_html_br():
    assert plain_from_status_html("a<br/>b") == "a\nb"


def test_visibility_badge_maps_mastodon_values():
    base = {"reblog": None, "account": {"acct": "a@b"}}
    assert "🌐" in visibility_badge({**base, "visibility": "public"})
    assert "🌙" in visibility_badge({**base, "visibility": "unlisted"})
    assert "🔒" in visibility_badge({**base, "visibility": "private"})
    assert "✉️" in visibility_badge({**base, "visibility": "direct"})
    assert visibility_badge({**base}) == ""


def test_visibility_on_boosted_inner_status():
    inner = {
        "visibility": "unlisted",
        "content": "<p>x</p>",
        "account": {"acct": "orig@x"},
    }
    outer = {"reblog": inner, "account": {"acct": "b@x"}}
    assert "🌙" in visibility_badge(outer)


def test_format_line_shows_visibility():
    f = StatusFormatter(colors=False)
    st = {
        "id": "1",
        "visibility": "private",
        "content": "<p>followers only</p>",
        "account": {"acct": "user@host"},
        "reblog": None,
    }
    line = f.format_line("$1", st)
    assert "$1" in line
    assert "🔒" in line
    assert "followers only" in line


def test_format_notification_shows_visibility():
    f = StatusFormatter(colors=False)
    note = {
        "type": "favourite",
        "account": {"acct": "fan@x"},
        "status": {
            "visibility": "direct",
            "content": "<p>secret</p>",
            "reblog": None,
            "account": {"acct": "me@x"},
        },
    }
    out = f.format_notification(note)
    assert "✉️" in out
    assert "fan@x" in out


def test_format_line_plain():
    f = StatusFormatter(colors=False)
    st = {
        "id": "1",
        "content": "<p>hi there</p>",
        "account": {"acct": "user@host"},
        "reblog": None,
    }
    line = f.format_line("$1", st)
    assert "$1" in line
    assert "@user@host" in line
    assert "hi there" in line


def test_media_attachment_note_counts_types():
    st = {
        "media_attachments": [
            {"type": "image"},
            {"type": "image"},
            {"type": "video"},
        ],
        "reblog": None,
    }
    assert "[+2 images, 1 video]" in media_attachment_note(st)


def test_media_attachment_alt_falls_back_to_alt_key():
    st = {
        "media_attachments": [{"type": "image", "alt": "from alt field"}],
        "reblog": None,
    }
    assert "from alt field" in media_attachment_note(st)


def test_media_attachment_note_includes_alt():
    st = {
        "media_attachments": [
            {"type": "image", "description": "A calico cat"},
            {"type": "image", "description": "Her bed"},
        ],
        "reblog": None,
    }
    note = media_attachment_note(st)
    assert "[+2 images]" in note
    assert "alt:" in note
    assert "calico cat" in note
    assert "Her bed" in note


def test_format_line_includes_media_suffix():
    f = StatusFormatter(colors=False)
    st = {
        "id": "1",
        "content": "<p>see pic</p>",
        "media_attachments": [{"type": "image", "description": "diagram"}],
        "account": {"acct": "user@host"},
        "reblog": None,
    }
    line = f.format_line("$1", st)
    assert "[+1 image]" in line
    assert "alt:" in line
    assert "diagram" in line
    assert "see pic" in line


def test_format_line_media_on_boosted_inner():
    inner = {
        "id": "9",
        "content": "<p>art</p>",
        "media_attachments": [{"type": "gifv"}],
        "account": {"acct": "artist@x"},
    }
    f = StatusFormatter(colors=False)
    st = {
        "id": "8",
        "content": "",
        "reblog": inner,
        "account": {"acct": "boost@x"},
    }
    line = f.format_line("$2", st)
    assert "[+1 GIF]" in line
    assert "art" in line


def test_format_line_multiline_display():
    f = StatusFormatter(colors=False)
    st = {
        "id": "2",
        "content": "<p>first</p><p>second</p>",
        "account": {"acct": "u@h"},
        "reblog": None,
    }
    out = f.format_line("$2", st)
    assert "first" in out and "second" in out
    assert "\n" in out
    assert "  first" in out or out.count("\n") >= 1
