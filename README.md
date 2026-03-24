# Fediquake

Terminal [Mastodon](https://joinmastodon.org/) client with a live home timeline stream, in the spirit of [jugyo/earthquake](https://github.com/jugyo/earthquake) (Twitter TUI).

## Requirements

- Python 3.10+
- [uv](https://docs.astral.sh/uv/) (recommended for installs and virtualenvs)

## Install and run

```bash
cd fediquake
uv sync
uv run fediquake
```

After install, you can also use `uv run fediquake` from the project root, or install into an environment with `uv pip install -e .` and run `fediquake`.

## Configuration

- Default config directory: XDG-style user config (via [platformdirs](https://pypi.org/project/platformdirs/)), e.g. `$XDG_CONFIG_HOME/fediquake` or `~/.config/fediquake` on Linux
- Config file: `config.yaml` inside that directory (created after OAuth)
- Override directory: `fediquake --config-dir /path/to/dir`
- **`colors`** — enable ANSI account highlighting (default on); **`color_depth`** — `basic` (16-color), `256`, or `truecolor` / `24bit` / `rgb`; if omitted, Fediquake picks from `COLORTERM` / `TERM` when possible. `NO_COLOR` disables escapes.

If you used an older release that stored config in `~/.fediquake/`, move `config.yaml` into the new directory (or pass `--config-dir` pointing at the old folder).

### Environment overrides (quick testing)

- `FEDIQUAKE_INSTANCE_URL` — e.g. `https://mastodon.social`
- `FEDIQUAKE_TOKEN` — OAuth access token (skips browser flow if already registered)

### First-time OAuth

1. Run `uv run fediquake`.
2. Enter your instance host or full URL.
3. Open the printed authorize URL, approve the app, paste the code into the terminal.

## Usage

- `:post your text here` → publish a new status (aliases `:toot`, `:p`). Optional visibility prefix: `--public`, `--unlisted` (🌙), `--private` / followers-only (🔒), `--direct` (✉️ DM-style).
- `:post` or `:post --unlisted` (etc.) then Enter → multiline mode (prompt `|`); **Ctrl+D (EOF)** sends, **Ctrl+C** cancels. Visibility on the first line applies to the whole post.
- `:reply $42 your text` → reply (alias `:r`); `:reply $42` alone → multiline at `|`, **Ctrl+D** sends.
- `$42` → show cached status (short id from timeline/stream).
- `$42 hello` → shorthand reply to that status.
- Other input does not post; commands start with `:` — try `:help`.

Other examples:

| Input | Action |
|--------|--------|
| `:post …` / `:toot …` | Publish (optional `--unlisted` / `--private` / `--direct` / `--public` first) |
| `:reply $n …` / `:r $n …` | Reply (same optional `--visibility` before the text) |
| `:recent 30` | Last 30 home statuses (REST) |
| `:search #fediquake` | Search statuses (API v2) |
| `:boost $1` / `:unboost $1` | Reblog / undo (target toot id) |
| `:fav $1` / `:unfav $1` | Favourite / undo |
| `:delete $1` | Delete (your status only) |
| `:reconnect` | Restart streaming (WebSocket or SSE) |
| `:stream` | Show stream transport and last successful connection |
| `:streams` | Show **home** / **local** / **remote** stream toggles |
| `:streams local on` | Turn on local public timeline (saved to config) |
| `:config` | Show config (secrets redacted) |
| `:exit` | Quit |

Use `--no-stream` to disable the streaming connection.

Instances that advertise a `wss://` streaming URL in `/api/v2/instance`. Fediquake picks the appropriate transport automatically.

### Multiple timelines (home / local / remote)

Three independent toggles (default: **home** only):

- **home** — Mastodon `user` stream (followed feed + notifications)
- **local** — `public:local` (public posts from your instance)
- **remote** — `public:remote` (public posts from other instances, not local-origin)

Live lines are prefixed with `[home]`, `[local]`, or `[remote]`.

With WebSocket, Fediquake opens **one** connection to `/api/v1/streaming?access_token=…` and sends a [`subscribe`](https://github.com/mastodon/mastodon/blob/main/streaming/index.js) frame per enabled channel (`{"type":"subscribe","stream":"user"}`, etc.). With SSE only (no `wss` in instance metadata), it uses **one HTTP stream per** enabled channel.

Persist toggles in `config.yaml`:

```yaml
streams:
  home: true
  local: true
  remote: false
```

Legacy single key `stream:` is still read if `streams` is omitted (`public` and `public:remote` both turn on the **remote** axis, which always subscribes as `public:remote`).

## Development

```bash
uv sync --group dev
uv run pytest
```

## License

MIT
