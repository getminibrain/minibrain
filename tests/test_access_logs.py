import logging

import pytest

from minibrain.telemetry.logs import ACCESS_LOGGER, QuietReads


def access_record(method: str, path: str, status: int) -> logging.LogRecord:
    return logging.LogRecord(
        ACCESS_LOGGER,
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", method, path, "1.1", status),
        None,
    )


@pytest.mark.parametrize(
    ("method", "path", "status", "kept"),
    [
        ("GET", "/api/models?page=1", 200, False),
        ("GET", "/api/jobs/7", 304, False),
        ("GET", "/api/models/x", 404, True),
        ("GET", "/api/models", 500, True),
        ("POST", "/api/models", 201, True),
        ("DELETE", "/api/models/x", 204, True),
        ("GET", "/v1/models", 200, True),
        ("GET", "/", 200, True),
        ("POST", "/internal/worker/check-in", 200, False),
        ("GET", "/internal/gateway/config?version=a&wait=25", 304, False),
        ("GET", "/readyz", 200, False),
        ("POST", "/internal/worker/check-in", 401, True),
        ("GET", "/readyz", 503, True),
    ],
)
def test_successful_ui_reads_and_machine_calls_drop_to_debug_and_everything_else_stays(
    method: str, path: str, status: int, kept: bool
) -> None:
    logging.getLogger(ACCESS_LOGGER).setLevel(logging.INFO)
    record = access_record(method, path, status)
    assert QuietReads().filter(record) is kept
    assert record.levelno == (logging.INFO if kept else logging.DEBUG)


def test_debug_level_shows_the_reads_again() -> None:
    logger = logging.getLogger(ACCESS_LOGGER)
    logger.setLevel(logging.DEBUG)
    try:
        assert QuietReads().filter(access_record("GET", "/api/models", 200)) is True
    finally:
        logger.setLevel(logging.NOTSET)
