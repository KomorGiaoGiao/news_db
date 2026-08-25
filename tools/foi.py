"""Public CLI for the rebuilt global family-office daily brief."""
from __future__ import annotations

import argparse
import atexit
import json
import os
import re
import signal
import sys
from pathlib import Path


def _load_project_env() -> None:
    path = Path(".env")
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if key and key not in os.environ:
            os.environ[key] = value.strip('"')


_load_project_env()

from tools.brief_pipeline import RERUNNABLE_STAGES, publish_run, rewrite_details, run, status
from tools.brief_publish import republish_details


_PROFILE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_PROFILE_ENV_RE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)")
_ENV_REFERENCE_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def _profile_environment(profile: str) -> dict[str, str]:
    if not _PROFILE_NAME_RE.fullmatch(profile):
        raise ValueError(f"invalid Codex profile name: {profile!r}")
    path = Path.home() / ".codex" / f"{profile}.env"
    if not path.is_file():
        raise RuntimeError(f"Codex profile environment file is missing: {path}")

    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _PROFILE_ENV_RE.fullmatch(line)
        if not match:
            raise ValueError(f"invalid environment assignment in {path}:{line_number}")
        key, value = match.groups()
        value = value.strip()
        if value[:1] in {"\"", "'"}:
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f"unterminated quoted value in {path}:{line_number}")
            value = value[1:-1]

        def _resolve_reference(reference: re.Match[str]) -> str:
            name = reference.group(1) or reference.group(2)
            return values.get(name, os.environ.get(name, ""))

        values[key] = _ENV_REFERENCE_RE.sub(_resolve_reference, value)
    return values


def _activate_profile(profile: str, previous_keys: set[str]) -> set[str]:
    values = _profile_environment(profile)
    for key in previous_keys:
        os.environ.pop(key, None)
    os.environ.update(values)
    os.environ["FOI_CODEX_PROFILE"] = profile
    print(f"[foi] activated Codex profile={profile}", flush=True)
    return set(values)


def _run_staged(args: argparse.Namespace) -> dict:
    downstream_profile = args.downstream_profile or os.environ.get("FOI_CODEX_PROFILE", "").strip()
    activated_keys = _activate_profile(args.discovery_profile, set())
    run(
        args.date,
        workspace=args.workspace,
        model=args.discovery_model,
        fresh=args.fresh,
        search_workers=args.search_workers,
        search_rounds=args.search_rounds,
        stop_after="discovery",
    )
    if args.stop_after == "discovery":
        return status(args.date, workspace=args.workspace)

    if not downstream_profile:
        raise ValueError("--downstream-profile is required when --discovery-model is used")
    _activate_profile(downstream_profile, activated_keys)
    return run(
        args.date,
        workspace=args.workspace,
        model=args.model,
        fresh=False,
        search_workers=args.search_workers,
        search_rounds=args.search_rounds,
        stop_after=args.stop_after,
    )


def _write_pid_file(path: Path | None) -> Path | None:
    if path is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{os.getpid()}\n", encoding="utf-8")
    print(f"[pid] wrote {path} pid={os.getpid()}", flush=True)
    return path


def _remove_pid_file(path: Path | None) -> None:
    if path is None or not path.exists():
        return
    try:
        if path.read_text(encoding="utf-8").strip() == str(os.getpid()):
            path.unlink()
            print(f"[pid] removed {path}", flush=True)
    except OSError as exc:
        print(f"[pid-warning] failed to remove {path}: {exc}", flush=True)


def _install_signal_logging() -> None:
    def _handler(signum, _frame) -> None:
        print(f"[signal] received {signum}", flush=True)
        raise SystemExit(128 + signum)

    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, _handler)


def main() -> int:
    parser = argparse.ArgumentParser(prog="foi", description="Global family-office daily brief.")
    parser.add_argument("--json", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "publish", "status", "rewrite-details"):
        command = commands.add_parser(name)
        command.add_argument("--date", required=True, help="YYYY-MM-DD")
        command.add_argument("--workspace", default=".")
        if name == "rewrite-details":
            command.add_argument("--model")
            command.add_argument("--workers", type=int, default=10)
            command.add_argument(
                "--item-id",
                action="append",
                default=[],
                help="Optional item_id; repeatable. Default: auto-detect unsplit published briefs",
            )
            command.add_argument(
                "--republish",
                action="store_true",
                help="After rewrite, overwrite Feishu detail docs for rewritten item_ids",
            )
            command.add_argument(
                "--refresh-all",
                action="store_true",
                help="Force a selected detail rewrite even when its existing page text passes validation",
            )
        if name == "run":
            command.add_argument("--model")
            command.add_argument(
                "--discovery-model",
                help="Use this model only for discovery, then continue with --model",
            )
            command.add_argument(
                "--discovery-profile",
                default="cf-fan",
                help="Codex profile for --discovery-model (default: cf-fan)",
            )
            command.add_argument(
                "--downstream-profile",
                help="Codex profile for fetch through publish; defaults to FOI_CODEX_PROFILE",
            )
            command.add_argument("--fresh", action="store_true")
            command.add_argument("--rerun-stage", choices=RERUNNABLE_STAGES)
            command.add_argument(
                "--rerun-token", default="",
                help=argparse.SUPPRESS,
            )
            command.add_argument("--search-workers", type=int, default=7)
            command.add_argument("--search-rounds", type=int, default=1, help="Independent discovery search rounds")
            command.add_argument(
                "--stop-after",
                choices=("discovery", "fetch", "review"),
                help="Exit cleanly after this stage without running later stages",
            )
            command.add_argument(
                "--pid-file",
                default="",
                help="Write scheduler pid here while running; removed on clean exit",
            )
            command.add_argument(
                "--detach-session",
                action="store_true",
                help="Create a new process group so parent shells can exit without reaping this run",
            )
    args = parser.parse_args()

    if args.command == "run":
        if args.discovery_model and args.rerun_stage:
            parser.error("--discovery-model cannot be combined with --rerun-stage")
        if args.detach_session:
            try:
                os.setpgrp()
                print(f"[session] new process group pgid={os.getpgrp()}", flush=True)
            except OSError as exc:
                print(f"[session-warning] setpgrp failed: {exc}", flush=True)
        _install_signal_logging()
        pid_path = Path(args.pid_file).expanduser() if args.pid_file else None
        _write_pid_file(pid_path)
        atexit.register(_remove_pid_file, pid_path)
        try:
            if args.discovery_model:
                result = _run_staged(args)
            else:
                result = run(
                    args.date,
                    workspace=args.workspace,
                    model=args.model,
                    fresh=args.fresh,
                    search_workers=args.search_workers,
                    search_rounds=args.search_rounds,
                    rerun_stage=args.rerun_stage,
                    rerun_token=args.rerun_token or None,
                    stop_after=args.stop_after,
                )
        except Exception:
            print("[foi] aborted with exception", flush=True)
            raise
        print(json.dumps(result, ensure_ascii=False) if args.json else result, flush=True)
        return 0

    if args.command == "rewrite-details":
        result = rewrite_details(
            args.date,
            args.item_id or None,
            workspace=args.workspace,
            model=args.model,
            workers=args.workers,
            refresh_all=args.refresh_all,
        )
        if args.republish and result.get("rewritten_ids"):
            from pathlib import Path as _Path
            run_dir = _Path(args.workspace).resolve() / "data" / "daily_brief" / args.date
            publish_result = republish_details(run_dir, result["rewritten_ids"])
            result = {**result, "republish": publish_result}
        print(json.dumps(result, ensure_ascii=False) if args.json else result, flush=True)
        return 0

    result = (
        publish_run(args.date, workspace=args.workspace)
        if args.command == "publish"
        else status(args.date, workspace=args.workspace)
    )
    print(json.dumps(result, ensure_ascii=False) if args.json else result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
