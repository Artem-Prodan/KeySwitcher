# Configures console and rotating file logging.
import logging
from pathlib import Path
from logging.handlers import RotatingFileHandler


LOG_DIRECTORY = Path(__file__).resolve().parent.parent / "logs"
LOG_FILE = LOG_DIRECTORY / "keyswitcher.log"

LOGGER_NAME = "keyswitcher"


def setup_logging(
    level: str = "INFO",
    file_enabled: bool = True,
    max_bytes: int = 1_048_576,
    backup_count: int = 3
) -> logging.Logger:

    logger = logging.getLogger(LOGGER_NAME)

    logger.setLevel(level)
    logger.propagate = False

    # Prevent duplicated handlers after repeated setup.
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)

    if file_enabled:
        try:
            LOG_DIRECTORY.mkdir(
                parents=True,
                exist_ok=True
            )

            file_handler = RotatingFileHandler(
                LOG_FILE,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8"
            )

            file_handler.setFormatter(formatter)

            logger.addHandler(file_handler)

        except OSError:
            logger.warning(
                "File logging is unavailable. "
                "Using console logging only."
            )

    return logger