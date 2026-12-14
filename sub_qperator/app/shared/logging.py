"""One log format for the server, the worker and the CLI."""

from __future__ import annotations

import logging
import os


def setup() -> None:
    logging.basicConfig(
        level=os.environ.get("SUB_QPERATOR_LOG", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def logger(name: str) -> logging.Logger:
    return logging.getLogger(f"sub_qperator.{name}")
