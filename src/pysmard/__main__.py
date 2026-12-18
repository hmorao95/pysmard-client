"""
This module runs the command-line interface as ``python -m pysmard``.

The ``smard`` console script runs the same :func:`pysmard.cli.cli`.
"""

from pysmard.cli import cli  # For the console-script entry point

if __name__ == "__main__":
    cli()
