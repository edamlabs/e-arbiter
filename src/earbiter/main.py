"""main: the console entry — builds the command tree and runs it on the process arguments."""

from earbiter.cli.app import build


def main() -> None:
    """Run `arbiter`."""
    build()()


if __name__ == "__main__":
    main()
