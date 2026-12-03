"""Unified CLI for Dictator (daemon, settings UI, models, devices, setup, doctor, service)."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from . import config as cfg_mod
from . import devices as devices_mod
from . import service as svc_mod
from . import transcriber as tr_mod


def _cmd_run(args: argparse.Namespace) -> int:
    from .app import run_daemon

    run_daemon(
        device_override=args.device,
        model_override=args.model,
        no_partial=args.no_partial,
    )
    return 0


def _cmd_settings(_args: argparse.Namespace) -> int:
    from .settings_app import main as settings_main

    settings_main()
    return 0


def _cmd_devices(_args: argparse.Namespace) -> int:
    cfg = cfg_mod.load()
    print(f"Audio Server: {devices_mod.pulse_server_name()}")
    mics = devices_mod.list_inputs()
    if not mics:
        print("No microphones detected.")
        return 1
    active, reason = devices_mod.resolve(
        cfg.audio.preferred_device or None,
        cfg.audio.preferred_source_name or None,
    )
    print(f"\n{'*':<2} {'Name':<36} {'Type':<10} {'Gain':<6} {'State':<10} {'ID'}")
    print("-" * 100)
    for d in mics:
        mark = ">" if (active and d.id == active.id) else " "
        gain = f"{int(round(d.volume * 100))}%" + (" (M)" if d.muted else "")
        tags = d.bus + (",def" if d.is_default else "")
        print(f"{mark:<2} {d.name:<36} {tags:<10} {gain:<6} {d.state:<10} {d.id}")
    if active:
        print(f"\nActive resolution: {active.name} ({reason})")
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    cfg = cfg_mod.load()
    action = getattr(args, "models_action", "list") or "list"
    if action == "download":
        target = args.model_id
        spec = tr_mod.get_model_spec(target)
        print(f"Downloading {spec.name} ({spec.id})...")
        tr_mod.download_model(
            spec.id,
            on_progress=lambda p, msg: print(f"  [{int(p * 100):3d}%] {msg}"),
        )
        print("Done.")
        return 0

    print(f"{'*':<2} {'ID':<24} {'Engine':<10} {'RAM':<9} {'Languages':<16} {'Status'}")
    print("-" * 82)
    for spec in tr_mod.MODEL_CATALOG:
        mark = ">" if spec.id == cfg.transcription.model else " "
        cached = "Cached" if tr_mod.is_model_downloaded(spec.id) else f"~{spec.disk_mb} MB"
        rec = " [Recommended]" if spec.recommended else ""
        print(
            f"{mark:<2} {spec.id:<24} {spec.engine:<10} ~{spec.ram_mb:<7} {spec.languages:<16} {cached}{rec}"
        )
    print("\nDownload a model: dictator models download <id>")
    return 0


def _cmd_doctor(_args: argparse.Namespace) -> int:
    print(f"Dictator v{__version__} — System Diagnostics\n")
    results = svc_mod.run_diagnostics()
    all_ok = True
    for r in results:
        tag = "\033[32mOK  \033[0m" if r.ok else "\033[33mWARN\033[0m"
        print(f"[{tag}] {r.name}: {r.detail}")
        if r.hint:
            print(f"       -> {r.hint}")
        if not r.ok and r.name != "Claude CLI (Agent Mode)":
            all_ok = False
    print()
    return 0 if all_ok else 1


def _cmd_service(args: argparse.Namespace) -> int:
    act = args.service_action
    if act == "install":
        ok, msg = svc_mod.install_service(start=not args.no_start)
        print(msg)
        return 0 if ok else 1
    if act == "uninstall":
        ok, msg = svc_mod.uninstall_service()
        print(msg)
        return 0 if ok else 1
    if act == "status":
        print(f"dictator.service: {svc_mod.service_status()}")
        return 0
    ok, msg = svc_mod.control_service(act)
    print(msg)
    return 0 if ok else 1


def _cmd_setup(args: argparse.Namespace) -> int:
    if getattr(args, "gui", False):
        from .ui.setup_wizard import run_setup_wizard

        completed, _handed_off = run_setup_wizard(allow_service_handoff=True)
        return 0 if completed else 1

    cfg = cfg_mod.load()
    if args.model:
        cfg.transcription.model = tr_mod.get_model_spec(args.model).id
    spec = tr_mod.get_model_spec(cfg.transcription.model)

    print(f"=== Dictator v{__version__} Setup ===")
    print(f"Selected speech model: {spec.name} ({spec.id})")

    if not tr_mod.is_model_downloaded(spec.id):
        print(f"Downloading {spec.name}...")
        tr_mod.download_model(
            spec.id,
            on_progress=lambda p, msg: print(f"  [{int(p * 100):3d}%] {msg}"),
        )
    else:
        print(f"Model '{spec.id}' already cached.")

    cfg_mod.save(cfg)
    print(f"Config saved to {cfg_mod.CONFIG_PATH}")

    if not args.no_service:
        ok, msg = svc_mod.install_service(start=True)
        print(msg)
        if not ok:
            return 1

    print("\nSetup complete! Launch 'dictator-config' anytime to pick your mic or model.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dictator",
        description="Local, privacy-first voice dictation and assistant for Linux",
    )
    parser.add_argument("--version", action="version", version=f"dictator {__version__}")
    # Support legacy root flags: `dictator --device ... --model ...`
    parser.add_argument("--device", type=str, default=None, help="Mic device name (overrides config)")
    parser.add_argument("--model", type=str, default=None, help="Speech model ID (overrides config)")
    parser.add_argument("--no-partial", action="store_true", help="Disable live partial typing")

    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="Run the Dictator daemon in the foreground")
    p_run.add_argument("--device", type=str, default=None)
    p_run.add_argument("--model", type=str, default=None)
    p_run.add_argument("--no-partial", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    for alias in ("settings", "config"):
        p_set = sub.add_parser(alias, help="Open the Settings & Audio Device Manager UI")
        p_set.set_defaults(func=_cmd_settings)

    p_dev = sub.add_parser("devices", help="List detected physical microphones")
    p_dev.set_defaults(func=_cmd_devices)

    p_mod = sub.add_parser("models", help="List or download speech-to-text models")
    mod_sub = p_mod.add_subparsers(dest="models_action")
    mod_sub.add_parser("list", help="List available models")
    p_dl = mod_sub.add_parser("download", help="Download a model by ID")
    p_dl.add_argument("model_id", help="Model ID (e.g. moonshine-small, parakeet-tdt-0.6b-v3)")
    p_mod.set_defaults(func=_cmd_models)

    p_doc = sub.add_parser("doctor", help="Check system dependencies, mics, models, and service")
    p_doc.set_defaults(func=_cmd_doctor)

    p_svc = sub.add_parser("service", help="Manage the systemd user service")
    p_svc.add_argument(
        "service_action",
        choices=["install", "uninstall", "start", "stop", "restart", "status"],
    )
    p_svc.add_argument("--no-start", action="store_true", help="Install without starting")
    p_svc.set_defaults(func=_cmd_service)

    p_setup = sub.add_parser("setup", help="Download default model, write config, and install service")
    p_setup.add_argument("--gui", action="store_true", help="Launch the visual First-Run Setup Studio")
    p_setup.add_argument("--model", type=str, default=None, help="Speech model ID to pre-download")
    p_setup.add_argument("--no-service", action="store_true", help="Skip systemd service installation")
    p_setup.set_defaults(func=_cmd_setup)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        sys.exit(_cmd_run(args))
    sys.exit(func(args))


if __name__ == "__main__":
    main()
