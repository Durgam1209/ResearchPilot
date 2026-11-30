import logging
import sys


def configure_logging(level: int = logging.INFO) -> None:
    """Configure consistent structured-style console logging."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
        stream=sys.stdout,
        force=True,
    )
