import argparse
import getpass
import sys
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

from thread_tui import __version__
from thread_tui.api.official_threads import OfficialThreadsApi
from thread_tui.app import ThreadTuiApp
from thread_tui.auth.account import (
    AccountStateError,
    load_active_user_id,
    save_active_user_id,
)
from thread_tui.auth.credentials import CredentialStoreError, KeyringCredentialStore
from thread_tui.auth.oauth import (
    OAuthClientSecret,
    OAuthConfig,
    OAuthConfigurationError,
    OAuthError,
    ThreadsOAuthClient,
)
from thread_tui.config.settings import Settings, SettingsError, load_settings
from thread_tui.diagnostics import diagnostic_report_json
from thread_tui.services.timeline import ThreadsService, TimelineService
from thread_tui.utils.logging import setup_logging


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="thread-tui",
        description="A keyboard-first terminal client for Threads.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Path to a TOML configuration file.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.add_parser("run", help="Start the terminal interface (default).")
    subparsers.add_parser("login", help="Authorize a Threads account with OAuth.")
    diagnostics = subparsers.add_parser(
        "diagnostics",
        help="Print or export redacted environment diagnostics.",
    )
    diagnostics.add_argument(
        "--output",
        type=Path,
        help="Create a new diagnostics file at this path (never overwrites).",
    )
    diagnostics.add_argument(
        "--error",
        help="Optional error description; known secrets, URLs, and content fields are redacted.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "login":
        return login()
    if args.command == "diagnostics":
        return export_diagnostics(args.output, args.error)
    return run(args.config)


def export_diagnostics(output_path: Path | None, error: str | None) -> int:
    report = diagnostic_report_json(error)
    if output_path is None:
        print(report, end="")
        return 0
    try:
        with output_path.expanduser().open("x", encoding="utf-8") as output_file:
            output_file.write(report)
    except FileExistsError:
        print(
            "thread-tui: diagnostics output already exists; choose another path.",
            file=sys.stderr,
        )
        return 2
    except OSError as exc:
        print(f"thread-tui: could not write diagnostics: {exc}", file=sys.stderr)
        return 2
    print(f"Redacted diagnostics written to {output_path}.")
    return 0


def run(config_path: Path | None) -> int:
    try:
        settings = load_settings(config_path=config_path)
        setup_logging()
    except (OSError, SettingsError) as exc:
        print(f"thread-tui: {exc}", file=sys.stderr)
        return 2

    service, note = build_service(settings)
    ThreadTuiApp(settings, service=service, connection_note=note).run()
    return 0


def build_service(settings: Settings) -> tuple[ThreadsService | None, str | None]:
    try:
        user_id = load_active_user_id()
    except AccountStateError as exc:
        return None, str(exc)
    if user_id is None:
        return None, "No saved account. Run `thread-tui login` first."

    try:
        store = KeyringCredentialStore()
        credentials = store.load(user_id)
    except CredentialStoreError as exc:
        return None, str(exc)
    if credentials is None:
        return None, "Stored credentials were not found. Run `thread-tui login` again."
    if credentials.expires_at is not None and credentials.expires_at <= datetime.now(UTC):
        return None, "Stored credentials have expired. Run `thread-tui login` again."

    adapter = OfficialThreadsApi(
        credentials.access_token,
        base_url=settings.api_base_url,
        requested_scopes=credentials.requested_scopes,
    )
    return TimelineService(adapter, settings), None


def login() -> int:
    try:
        config = OAuthConfig.from_environment()
        client_secret = OAuthClientSecret.from_environment()
        store = KeyringCredentialStore()
    except (OAuthConfigurationError, CredentialStoreError) as exc:
        print(f"thread-tui: {exc}", file=sys.stderr)
        return 2

    with ThreadsOAuthClient(config, client_secret, store) as client:
        authorization_url = client.build_authorization_url()
        print("Open this URL in a browser and approve the requested permissions:")
        print(authorization_url)
        print(f"Requested permissions: {', '.join(config.scopes)}")
        try:
            webbrowser.open(authorization_url)
        except Exception:
            pass
        print(
            "After approval, copy the complete callback URL from the browser "
            "and paste it below. Input is hidden."
        )
        try:
            callback_url = getpass.getpass("Callback URL: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nthread-tui: login cancelled.", file=sys.stderr)
            return 1
        if not callback_url:
            print("thread-tui: no callback URL was provided.", file=sys.stderr)
            return 1

        try:
            credentials = client.complete_authorization(callback_url)
        except (OAuthError, CredentialStoreError) as exc:
            print(f"thread-tui: {exc}", file=sys.stderr)
            return 1

    try:
        save_active_user_id(credentials.user_id)
    except AccountStateError as exc:
        print(f"thread-tui: {exc}", file=sys.stderr)
        return 1

    print(f"Authorized Threads user {credentials.user_id}.")
    if credentials.expires_at is not None:
        print(
            "The access token expires at "
            f"{credentials.expires_at.astimezone(UTC):%Y-%m-%d %H:%M UTC}."
        )
    print("Run `thread-tui` to start the Threads client.")
    return 0
