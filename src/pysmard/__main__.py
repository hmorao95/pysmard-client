"""
Module entry point enabling ``python -m pysmard``.

Running the package as a module delegates to :func:`pysmard.core.main`, which
launches the Fire-generated command-line interface, the same as the ``smard``
console script.
"""

from __future__ import annotations

from pysmard.core import main

if __name__ == "__main__":
    main()
