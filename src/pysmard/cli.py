"""
This module provides the command-line interface of ``smard``.

The :class:`_Cli` facade over :class:`~pysmard.SMARD`, which `python-fire
<https://github.com/google/python-fire>`_ turns into a command-line
interface, and :func:`cli`, the console-script entry point.

Command line:
    smard data 4068,4067 --start 2026-11-01 --end 2026-11-07 --out solar_wind.csv
    smard filters --query wind
"""

from __future__ import annotations  # For postponed evaluation of annotations

from pathlib import Path  # For checking whether the CSV exists
from typing import TYPE_CHECKING, Any  # For type-only imports and the update options

import requests  # For the HTTP errors the CLI reports

# Shared plumbing of the wrappers (logging, throttle, retries, CLI, frames).
from wrapkit.cli import (
    as_text,  # For passing Fire values on as text
    resolve_out,  # For sending bare file names to outputs/
    run,  # For running the Fire CLI with one-line errors
    set_parse_fns,  # For keeping raw arguments as text
)
from wrapkit.io import write_frame  # For writing a result to a file
from wrapkit.log import configure_logging  # For the CLI's console and file logging

from pysmard.client import SMARD, _log  # For the client and the package logger
from pysmard.filters import filters  # For the filter table command

if TYPE_CHECKING:
    # Imported only for type checking; these names are used purely in annotations.

    # polars is an optional extra, imported lazily at runtime (as_polars).
    import pandas as pd  # For the frame type in annotations

# Marks the handlers the CLI installs, so a second call replaces them.
_CLI_HANDLER_FLAG = "_pysmard_cli_handler"


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
# CLI arguments kept as typed: python-fire would read ``4068,4067`` as a tuple
# and ``2026-11-30`` as text but ``2026`` as a number.
_RAW_TEXT_ARGS = ("filter", "region", "start", "end", "query", "timestamp")

# Bare boolean flags pinned to True by cli(), so ``--tidy`` works anywhere.
_BOOL_FLAGS = ("tidy", "keep_missing")


class _Cli:
    """
    This class is the command-line facade over :class:`SMARD`, exposed through python-fire.

    Each method becomes a subcommand. Tables are returned as text; with
    ``--out`` the result is written instead (the suffix picks CSV, Excel,
    Parquet or JSON) and a bare filename goes into ``outputs/``. Several
    filters are separated by ``,``.
    """

    def __init__(self, log_level: str = "WARNING", log_file: str | None = None) -> None:
        """
        This method sets up CLI logging and a default :class:`SMARD` client.

        Tests replace ``SMARD`` with a client fed by a fake session.

        Args:
            log_level (str): Console log threshold: ``DEBUG``, ``INFO``,
                ``WARNING`` (default) or ``ERROR``; logs go to stderr.
            log_file (str | None): Append a full DEBUG log to this file; a
                bare filename is written into ``outputs/``.
        """
        configure_logging(
            _log,
            log_level,
            resolve_out(log_file) if log_file else None,
            flag=_CLI_HANDLER_FLAG,
        )
        self._smard = SMARD()

    @staticmethod
    def _show(frame: pd.DataFrame, out: str | None) -> str:
        """
        This method renders a frame as text, or writes it to ``out``.

        Args:
            frame (pd.DataFrame): The result.
            out (str | None): Destination; the suffix picks the format.

        Returns:
            str: The table, or a status line naming the file written.
        """
        if out:
            written = write_frame(frame, resolve_out(out))
            return f"Wrote {len(frame):,} rows -> {written}"
        return frame.to_string(index=False)

    def data(
        self,
        filter: str,
        region: str = "DE",
        resolution: str = "hour",
        start: str | None = None,
        end: str | None = None,
        keep_missing: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
        tidy: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
        out: str | None = None,
    ) -> str:
        """
        This method fetches the values of one or more series.

        Args:
            filter (str): Filter ids or names, separated by ``,``.
            region (str): Region code.
            resolution (str): Resolution.
            start (str | None): First instant; the latest chunk by default.
            end (str | None): Last instant (a date alone: its whole day).
            keep_missing (bool): Keep intervals without a value.
            tidy (bool): Return the tidy long shape.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        frame = self._smard.get_data(
            filter,
            region,
            resolution,
            as_text(start),
            as_text(end),
            keep_missing=keep_missing,
            tidy=tidy,
        )
        return self._show(frame, out)

    def latest(
        self,
        filter: str,
        region: str = "DE",
        resolution: str = "hour",
        tidy: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
        out: str | None = None,
    ) -> str:
        """
        This method shows the latest published value of each series.

        Args:
            filter (str): Filter ids or names, separated by ``,``.
            region (str): Region code.
            resolution (str): Resolution.
            tidy (bool): Return the tidy long shape.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        frame = self._smard.latest(filter, region, resolution, tidy=tidy)
        return self._show(frame, out)

    def filters(
        self,
        category: str | None = None,
        query: str = "",
        out: str | None = None,
    ) -> str:
        """
        This method lists the known filters (no request is sent).

        Args:
            category (str | None): ``generation``, ``consumption``,
                ``generation_forecast``, ``consumption_forecast`` or
                ``price``.
            query (str): Keep the filters whose name contains this text.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        return self._show(filters(category, query), out)

    def index(self, filter: str, region: str = "DE", resolution: str = "hour") -> str:
        """
        This method lists the chunks of a series (their UTC starts).

        Args:
            filter (str): One filter id or name.
            region (str): Region code.
            resolution (str): Resolution.

        Returns:
            str: One chunk start per line, oldest first.
        """
        stamps = self._smard.index(filter, region, resolution)
        return "\n".join(s.isoformat() for s in stamps)

    def table(
        self,
        filter: str,
        region: str = "DE",
        timestamp: str | None = None,
        out: str | None = None,
    ) -> str:
        """
        This method shows one chunk of quarter-hour table data.

        Args:
            filter (str): One filter id or name.
            region (str): Region code.
            timestamp (str | None): A chunk start in milliseconds, or a date
                inside the week; the latest chunk by default.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        when: object = timestamp
        if timestamp is not None and str(timestamp).strip().isdigit():
            when = int(str(timestamp).strip())
        return self._show(self._smard.table_data(filter, region, when), out)

    def update_csv(
        self,
        path: str,
        filter: str,
        region: str = "DE",
        resolution: str = "hour",
        start: str | None = None,
        lookback_days: int = 7,
        tidy: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
    ) -> str:
        """
        This method updates a CSV incrementally and reports the row count.

        Args:
            path (str): CSV to create or update; a bare name goes to ``outputs/``.
            filter (str): Filter ids or names, separated by ``,``.
            region (str): Region code.
            resolution (str): Resolution.
            start (str | None): First instant on the initial run.
            lookback_days (int): Days re-fetched on later runs.
            tidy (bool): Keep the CSV in the tidy long shape.

        Returns:
            str: A status line with the number of rows added or revised.
        """
        path = resolve_out(path)
        kwargs: dict[str, Any] = {
            "region": region,
            "resolution": resolution,
            "tidy": tidy,
        }
        if start and not Path(path).exists():
            kwargs["start"] = as_text(start)
        changed = self._smard.update_csv(
            path, filter, lookback_days=lookback_days, **kwargs
        )
        return f"Wrote {len(changed):,} new/revised rows -> {path}"


# Fire stores parse functions on the methods themselves; registering them here
# means fire.Fire(_Cli, ...) behaves the same in tests as through cli().
set_parse_fns(_Cli, dict.fromkeys(_RAW_TEXT_ARGS, str))


def cli() -> None:
    """
    This function runs the Fire-generated command-line interface (the console script).

    An expected error (unknown filter, region or resolution, a bad date, no
    data for a combination, SMARD error, HTTP failure) prints a concise
    ``Error: ...`` message on stderr and exits with code 1; the traceback
    goes to the log.
    """
    run(
        _Cli,
        name="smard",
        logger=_log,
        expected=(ValueError, RuntimeError, requests.RequestException),
        bool_flags=_BOOL_FLAGS,
    )


#: The entry point's former name, still exported as ``pysmard.main``.
main = cli
