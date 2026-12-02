"""cli/app: the `arbiter` command tree — built here, every command registered here."""

from cyclopts import App

from earbiter.cli.commands.run import run
from earbiter.cli.commands.serve import serve
from earbiter.cli.commands.status import status
from earbiter.cli.commands.version import version


def build() -> App:
    """The `arbiter` tree with every command on it."""
    app = App(name="arbiter", help="GPU memory arbiter for Docker Compose.")
    app.command(version)
    app.command(status)
    app.command(serve)
    app.command(run)
    return app
