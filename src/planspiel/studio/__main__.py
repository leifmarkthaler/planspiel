"""python -m planspiel.studio [DIR ...] - the read-only Studio on this computer."""
import argparse
import ipaddress
import sys

LOOPBACK_NAMES = {"localhost"}


def is_loopback(host: str) -> bool:
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m planspiel.studio",
                                     description="Planspiel Studio (read-only): experiment results, worlds, "
                                                 "scenarios and validation in the browser")
    parser.add_argument("dirs", nargs="*", default=["experiments/out"],
                        help="folders searched for experiment results (default experiments/out)")
    parser.add_argument("--host", default="127.0.0.1", help="a loopback address only (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="the port (default 8765)")
    parser.add_argument("--scenario-module", action="append", default=[], metavar="MODULE",
                        help="a scenario module besides Planspiel's packaged ones that playback may import "
                             "(repeatable) - playback runs its code; a result folder never chooses it")
    args = parser.parse_args(argv)
    if not is_loopback(args.host):
        parser.error(f"--host {args.host}: Studio is single-user (one shared token) and listens on this computer only "
                     "(127.0.0.1, ::1 or localhost)")
    try:
        import uvicorn
        from .access import NoToken
        from .app import create_app
    except ImportError as e:
        print(f"Studio needs its extra: uv pip install \"planspiel[studio]\" ({e.name} is missing)", file=sys.stderr)
        return 2
    try:
        app = create_app(args.dirs, host=args.host, scenario_modules=args.scenario_module)
    except NoToken as e:
        print(f"Studio: {e}", file=sys.stderr)
        return 2
    print(f"Planspiel Studio on http://{args.host}:{args.port} - reading {', '.join(args.dirs)}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
