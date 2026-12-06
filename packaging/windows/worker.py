import multiprocessing
import sys


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: worker.py {spade|simfleet} [arguments]")

    component = sys.argv.pop(1)

    if component == "spade":
        from spade.cli import cli

        cli()
    elif component == "simfleet":
        from simfleet.cli import main as simfleet_main

        simfleet_main()
    else:
        raise SystemExit(f"Unknown component: {component}")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
