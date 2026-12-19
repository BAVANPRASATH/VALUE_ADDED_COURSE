"""Command-line entry point: ``python -m usb_sentinel``."""

from __future__ import annotations

import argparse
import sys

from .config import APP_NAME, VERSION, ConfigError, Settings


def verify_cli(settings: Settings) -> int:
    """Headless integrity check (exit code 0 = valid, 1 = issues found)."""
    from .agents import AuditAgent
    from .database import Database

    agent = AuditAgent(Database(settings.db_path), settings.anchor_path)
    report = agent.verify_chain()
    print(f"{APP_NAME} {VERSION} - Audit integrity verification")
    print(f"Database        : {settings.db_path}")
    print(f"Sealed anchor   : {settings.anchor_path}  [{report.anchor_status}]")
    print(f"Events checked  : {report.events_checked}")
    print(f"Database head   : seq {report.db_head_seq}  {report.db_head_hash}")
    print(f"Anchor head     : seq {report.anchor_seq}  {report.anchor_hash}")
    print(f"Result          : {report.summary()}")
    for issue in report.issues:
        where = f"record #{issue.seq}" if issue.seq is not None else "anchor/database"
        print(f"  - [{issue.code}] {where}: {issue.message}")
    return 0 if report.valid else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="usb-sentinel",
        description=(
            "USB Sentinel - a record-and-deter controlled USB file transfer system "
            "with a metadata-only, hash-chained audit trail."
        ),
    )
    parser.add_argument(
        "--home",
        metavar="DIR",
        help="Data directory (default: $USB_SENTINEL_HOME or %%LOCALAPPDATA%%\\USBSentinel).",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify the audit log integrity headlessly and exit (no GUI).",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = Settings.load(args.home)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if args.verify:
        return verify_cli(settings)

    try:
        from .ui.app import run_app
    except ImportError as exc:  # pragma: no cover - depends on Python build
        print(f"Tkinter is required to run the desktop interface: {exc}", file=sys.stderr)
        return 1
    try:
        run_app(settings)
    except Exception as exc:  # surface startup errors clearly on the console
        print(f"{APP_NAME} failed to start: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
