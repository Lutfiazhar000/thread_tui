import argparse
import sys
from pathlib import Path

from thread_tui import __version__
from thread_tui.app import ThreadTuiApp
from thread_tui.config.settings import SettingsError, load_settings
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
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        settings = load_settings(config_path=args.config)
        setup_logging()
    except (OSError, SettingsError) as exc:
        print(f"thread-tui: {exc}", file=sys.stderr)
        return 2

    ThreadTuiApp(settings).run()
    return 0
