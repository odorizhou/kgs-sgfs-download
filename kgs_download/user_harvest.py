"""Long-running KGS session that collects unique usernames for archive batch configs.

Requires the KGS JSON client from Kgs-bot on PYTHONPATH, e.g.:
  export PYTHONPATH=/path/to/Kgs-bot/src
  export KGS_USERNAME=... KGS_PASSWORD=...
  kgs-harvest-users --output users.txt --duration-hours 24
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

DEFAULT_ROOMS = (13, 354)  # English Game Room, Computer Go Room

# Import KgsClient (Kgs-bot) after sys.path setup
_KgsClient: Any = None
_KgsStatus: Any = None


def _find_project_root() -> Path:
    """Package layout: kgs_download/user_harvest.py -> project root is parent of kgs_download."""
    return Path(__file__).resolve().parent.parent


def load_harvest_env(env_file: Path | None = None) -> None:
    """Load .env into the process. Prefer explicit path, then CWD, then project root."""
    if env_file is not None:
        load_dotenv(env_file, override=False)
        return
    cwd = Path.cwd() / ".env"
    if cwd.is_file():
        load_dotenv(cwd, override=False)
        return
    root = _find_project_root() / ".env"
    if root.is_file():
        load_dotenv(root, override=False)
        return
    load_dotenv(override=False)


def _ensure_kgs_import() -> tuple[Any, Any]:
    global _KgsClient, _KgsStatus
    if _KgsClient is not None:
        return _KgsClient, _KgsStatus

    extra = os.environ.get("KGS_BOT_SRC_PATH", "").strip()
    if extra:
        path = Path(extra).resolve()
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))
    candidates = [
        Path("/workspace/Kgs-bot/src"),
        Path(__file__).resolve().parent.parent.parent / "Kgs-bot" / "src",
    ]
    for p in candidates:
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))

    try:
        from kgs_client import KgsClient, KgsStatus

        _KgsClient = KgsClient
        _KgsStatus = KgsStatus
    except ImportError as e:
        raise ImportError(
            "Could not import kgs_client from Kgs-bot. Set PYTHONPATH to Kgs-bot/src "
            "or set KGS_BOT_SRC_PATH to that directory. Original error: "
            + repr(e)
        ) from e
    return _KgsClient, _KgsStatus


class NameCollector:
    """Thread-safe set of KGS usernames."""

    def __init__(self, exclude: str | None = None) -> None:
        self._lock = threading.Lock()
        self._names: set[str] = set()
        self._exclude = (exclude or "").strip() or None

    def add(self, name: str | None) -> None:
        if not name or not isinstance(name, str):
            return
        n = name.strip()
        if not n:
            return
        if self._exclude and n == self._exclude:
            return
        with self._lock:
            self._names.add(n)

    def extend(self, names: set[str]) -> None:
        with self._lock:
            for n in names:
                if n and (not self._exclude or n != self._exclude):
                    self._names.add(n)

    def snapshot(self) -> set[str]:
        with self._lock:
            return set(self._names)

    def count(self) -> int:
        with self._lock:
            return len(self._names)


def _names_from_user_obj(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, dict):
        u = obj.get("user")
        if isinstance(u, dict):
            n = u.get("name")
            if isinstance(n, str):
                out.append(n)
        n = obj.get("name")
        if isinstance(n, str) and "user" not in obj:
            out.append(n)
    elif isinstance(obj, str):
        out.append(obj)
    return out


def _walk_players_blob(obj: Any, collector: NameCollector, depth: int = 0) -> None:
    if depth > 24:
        return
    if isinstance(obj, dict):
        if "user" in obj and isinstance(obj["user"], dict):
            n = obj["user"].get("name")
            if isinstance(n, str):
                collector.add(n)
        for v in obj.values():
            _walk_players_blob(v, collector, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _walk_players_blob(v, collector, depth + 1)


def install_handlers(
    client: Any,
    collector: NameCollector,
    orig_handlers: dict[str, Callable[..., Any]],
) -> None:
    """Register name-extraction handlers; chain to previous handlers where needed."""

    def _chain(msg_type: str, msg: dict[str, Any]) -> None:
        h = orig_handlers.get(msg_type)
        if h:
            try:
                h(msg)
            except Exception as e:
                logger.error("Chained handler %s failed: %s", msg_type, e)

    def _user_added(msg: dict[str, Any]) -> None:
        u = msg.get("user")
        if isinstance(u, dict):
            collector.add(u.get("name"))
        _chain("USER_ADDED", msg)

    def _user_removed(msg: dict[str, Any]) -> None:
        u = msg.get("user")
        if isinstance(u, dict):
            collector.add(u.get("name"))
        _chain("USER_REMOVED", msg)

    def _user_update(msg: dict[str, Any]) -> None:
        u = msg.get("user")
        if isinstance(u, dict):
            collector.add(u.get("name"))
        _chain("USER_UPDATE", msg)

    def _room_join(msg: dict[str, Any]) -> None:
        users = msg.get("users")
        if isinstance(users, list):
            for u in users:
                for n in _names_from_user_obj(u):
                    collector.add(n)
        room = msg.get("room")
        if isinstance(room, dict):
            ru = room.get("users")
            if isinstance(ru, list):
                for u in ru:
                    if isinstance(u, str):
                        collector.add(u)
                    elif isinstance(u, dict):
                        collector.add(u.get("name"))
        _chain("ROOM_JOIN", msg)

    def _game_join(msg: dict[str, Any]) -> None:
        if not isinstance(msg, dict):
            return
        for u in msg.get("users") or []:
            for n in _names_from_user_obj(u):
                collector.add(n)
        game = msg.get("game")
        if isinstance(game, dict):
            _walk_players_blob(game.get("players"), collector)
            obs = game.get("observers") or []
            if isinstance(obs, list):
                for o in obs:
                    if isinstance(o, str):
                        collector.add(o)
                    elif isinstance(o, dict):
                        collector.add(o.get("name"))
        _chain("GAME_JOIN", msg)

    def _game_list(msg: dict[str, Any]) -> None:
        games = msg.get("games") or []
        if isinstance(games, dict):
            games = list(games.values())
        if isinstance(games, list):
            for g in games:
                if not isinstance(g, dict):
                    continue
                _walk_players_blob(g.get("players"), collector)
                ip = g.get("initialProposal") or {}
                if isinstance(ip, dict):
                    for p in ip.get("players") or []:
                        _walk_players_blob(p, collector)
        _chain("GAME_LIST", msg)

    def _challenge_proposal(msg: dict[str, Any]) -> None:
        prop = msg.get("proposal") or {}
        if isinstance(prop, dict):
            for p in prop.get("players") or []:
                _walk_players_blob(p, collector)
        _chain("CHALLENGE_PROPOSAL", msg)

    def _challenge_final(msg: dict[str, Any]) -> None:
        prop = msg.get("proposal") or {}
        if isinstance(prop, dict):
            for p in prop.get("players") or []:
                _walk_players_blob(p, collector)
        _chain("CHALLENGE_FINAL", msg)

    def _login_success(msg: dict[str, Any]) -> None:
        for key in ("user", "you"):
            u = msg.get(key)
            if isinstance(u, dict):
                collector.add(u.get("name"))
        _chain("LOGIN_SUCCESS", msg)

    def _chat(msg: dict[str, Any]) -> None:
        u = msg.get("user")
        if isinstance(u, str):
            collector.add(u)
        elif isinstance(u, dict):
            collector.add(u.get("name"))
        _chain("CHAT", msg)

    client.register_handler("USER_ADDED", _user_added)
    client.register_handler("USER_REMOVED", _user_removed)
    client.register_handler("USER_UPDATE", _user_update)
    client.register_handler("ROOM_JOIN", _room_join)
    client.register_handler("GAME_JOIN", _game_join)
    client.register_handler("GAME_LIST", _game_list)
    client.register_handler("CHALLENGE_PROPOSAL", _challenge_proposal)
    client.register_handler("CHALLENGE_FINAL", _challenge_final)
    client.register_handler("LOGIN_SUCCESS", _login_success)
    client.register_handler("CHAT", _chat)


def _save_names(path: Path, names: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = sorted(names, key=str.lower)
    text = "\n".join(lines) + ("\n" if lines else "")
    fd, tmp = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load_names_file(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.add(line)
    return out


def _poll_startup(client: Any, timeout: float = 10.0) -> None:
    _, KgsStatus = _ensure_kgs_import()
    if client.status != KgsStatus.LOGGED_IN:
        return
    try:
        client.poll_messages(timeout=timeout)
    except Exception as e:
        logger.debug("Startup poll: %s", e)


def join_lists_and_rooms(client: Any, room_ids: tuple[int, ...]) -> None:
    """Join global actives/challenges and each room; clear _joined_rooms first after relogin."""
    client._joined_rooms.clear()
    logger.info("Joining global games lists (ACTIVES, CHALLENGES)...")
    client.join_global_games()
    _poll_startup(client, 10.0)
    for rid in room_ids:
        logger.info("Joining room %s", rid)
        client.join_room(rid)
        _poll_startup(client, 10.0)


def _initial_login(client: Any) -> bool:
    """First connection: no logout."""
    _, KgsStatus = _ensure_kgs_import()
    ok = client.login()
    if not ok:
        logger.error("login() returned False")
        return False
    _poll_startup(client, 30.0)
    if client.status != KgsStatus.LOGGED_IN:
        logger.warning("Not LOGGED_IN after login + poll; retrying login once")
        if not client.login():
            return False
        _poll_startup(client, 30.0)
    return client.status == KgsStatus.LOGGED_IN


def _relogin(client: Any) -> bool:
    _, KgsStatus = _ensure_kgs_import()
    try:
        client.logout()
    except Exception:
        pass
    client._joined_rooms.clear()
    ok = client.login()
    if not ok:
        logger.error("login() returned False")
        return False
    _poll_startup(client, 30.0)
    if client.status != KgsStatus.LOGGED_IN:
        logger.warning("Not LOGGED_IN after login + poll; retrying login once")
        if not client.login():
            return False
        _poll_startup(client, 30.0)
    return client.status == KgsStatus.LOGGED_IN


def run_harvest(
    username: str,
    password: str,
    output: Path,
    *,
    room_ids: tuple[int, ...] = DEFAULT_ROOMS,
    duration_seconds: float,
    save_interval: float = 300.0,
    keepalive_interval: float = 15.0,
) -> int:
    _ensure_kgs_import()
    from kgs_client import KgsClient, KgsStatus

    names = _load_names_file(output)
    collector = NameCollector(exclude=username)
    collector.extend(names)
    logger.info(
        "Loaded %s names from %s; collecting for %.1f s",
        len(names),
        output,
        duration_seconds,
    )

    client = KgsClient(username, password)
    orig_handlers = dict(client.message_handlers)
    install_handlers(client, collector, orig_handlers)

    if not _initial_login(client):
        logger.error("Initial login failed")
        return 1

    join_lists_and_rooms(client, room_ids)

    deadline = time.monotonic() + duration_seconds
    last_save = time.monotonic()
    last_keepalive = time.monotonic()

    stop_event = threading.Event()

    def _save_now() -> None:
        nonlocal last_save
        snap = collector.snapshot()
        _save_names(output, snap)
        last_save = time.monotonic()
        logger.info("Saved %s unique names to %s", len(snap), output)

    def _on_signal(signum: int, frame: Any) -> None:
        logger.info("Signal %s — saving and exiting", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    while not stop_event.is_set() and time.monotonic() < deadline:
        if client.status != KgsStatus.LOGGED_IN:
            logger.warning("Session lost — re-logging in")
            if client.needs_full_relogin():
                client.clear_full_relogin_flag()
            if not _relogin(client):
                logger.error("Re-login failed; retry in 30s")
                time.sleep(30.0)
                continue
            join_lists_and_rooms(client, room_ids)

        try:
            client.poll_messages(timeout=30.0)
        except Exception as e:
            logger.warning("poll_messages: %s", e)
            if client.should_relogin_due_to_server_errors():
                logger.warning("Server errors threshold — re-login")
                client.reset_server_error_count()
                if not _relogin(client):
                    time.sleep(10.0)
                    continue
                join_lists_and_rooms(client, room_ids)

        now = time.monotonic()
        if now - last_keepalive >= keepalive_interval:
            client.send_keepalive(timeout=15.0)
            last_keepalive = now

        if now - last_save >= save_interval:
            _save_now()

    _save_now()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Collect KGS usernames while connected (needs Kgs-bot kgs_client on PYTHONPATH).",
    )
    p.add_argument(
        "--output",
        "-o",
        type=Path,
        default=Path("harvested_users.txt"),
        help="Text file: one username per line (merged with existing)",
    )
    p.add_argument(
        "--duration-hours",
        type=float,
        default=None,
        help="How long to run (hours).",
    )
    p.add_argument(
        "--duration-minutes",
        type=float,
        default=None,
        help="How long to run (minutes). Overrides hours if both set.",
    )
    p.add_argument(
        "--save-interval-seconds",
        type=float,
        default=300.0,
        help="Write merged unique names to --output at this interval (default 300).",
    )
    p.add_argument(
        "--keepalive-interval-seconds",
        type=float,
        default=15.0,
        help="How often to send GLOBAL_LIST_JOIN_REQUEST keepalive (default 15).",
    )
    p.add_argument(
        "--room",
        type=int,
        action="append",
        dest="rooms",
        default=None,
        help="Room channel id to join (repeatable). Default: 13 and 354.",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Debug logging",
    )
    p.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Dotenv file (default: .env in current directory, else project .env next to kgs_download).",
    )
    args = p.parse_args(argv)

    load_harvest_env(args.env_file)

    root = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=root, format="%(levelname)s %(message)s")

    user = os.environ.get("KGS_USERNAME", "").strip()
    password = os.environ.get("KGS_PASSWORD", "").strip()
    if not user or not password:
        logger.error(
            "Set KGS_USERNAME and KGS_PASSWORD in `.env` (see .env.example) or the environment."
        )
        return 1

    if args.duration_minutes is not None:
        duration_s = float(args.duration_minutes) * 60.0
    elif args.duration_hours is not None:
        duration_s = float(args.duration_hours) * 3600.0
    else:
        duration_s = 24.0 * 3600.0

    rooms = tuple(args.rooms) if args.rooms else DEFAULT_ROOMS

    return run_harvest(
        user,
        password,
        args.output,
        room_ids=rooms,
        duration_seconds=duration_s,
        save_interval=args.save_interval_seconds,
        keepalive_interval=args.keepalive_interval_seconds,
    )


if __name__ == "__main__":
    sys.exit(main())
