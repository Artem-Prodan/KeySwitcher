import logging
from logging.handlers import RotatingFileHandler

import pytest

from services import logging_setup


@pytest.fixture
def log_path(tmp_path, monkeypatch):
    directory = tmp_path / "logs"
    path = directory / "keyswitcher.log"

    monkeypatch.setattr(
        logging_setup,
        "LOG_DIRECTORY",
        directory
    )

    monkeypatch.setattr(
        logging_setup,
        "LOG_FILE",
        path
    )

    yield path

    logger = logging.getLogger(
        logging_setup.LOGGER_NAME
    )

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()


def test_console_logging(log_path):
    logger = logging_setup.setup_logging(
        file_enabled=False
    )

    assert len(logger.handlers) == 1

    assert isinstance(
        logger.handlers[0],
        logging.StreamHandler
    )

    assert not log_path.exists()


def test_file_logging(log_path):
    logger = logging_setup.setup_logging()

    logger.info("Test log message")

    for handler in logger.handlers:
        handler.flush()

    assert log_path.exists()

    assert "Test log message" in (
        log_path.read_text(encoding="utf-8")
    )


def test_log_level(log_path):
    logger = logging_setup.setup_logging(
        level="DEBUG",
        file_enabled=False
    )

    assert logger.level == logging.DEBUG


def test_no_duplicate_handlers(log_path):
    logging_setup.setup_logging(
        file_enabled=False
    )

    logger = logging_setup.setup_logging(
        file_enabled=False
    )

    assert len(logger.handlers) == 1


def test_rotating_file_handler(log_path):
    logger = logging_setup.setup_logging(
        max_bytes=1024,
        backup_count=2
    )

    file_handler = next(
        handler
        for handler in logger.handlers
        if isinstance(handler, RotatingFileHandler)
    )

    assert file_handler.maxBytes == 1024
    assert file_handler.backupCount == 2


def test_log_rotation(log_path):
    logger = logging_setup.setup_logging(
        max_bytes=100,
        backup_count=2
    )

    for _ in range(10):
        logger.info("Test message for log rotation")

    assert log_path.exists()
    assert log_path.with_suffix(".log.1").exists()


def test_file_logging_failure(log_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("File unavailable")

    monkeypatch.setattr(
        logging_setup,
        "RotatingFileHandler",
        fail
    )

    logger = logging_setup.setup_logging()

    assert len(logger.handlers) == 1