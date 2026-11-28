import json
import logging
from datetime import UTC, datetime

from fly_bridge.jsonl_log import JsonlLog

STARTED = datetime(2026, 11, 28, 16, 17, 22, tzinfo=UTC)


def test_one_json_record_per_line(tmp_path):
    log = JsonlLog(tmp_path, started=STARTED)
    log.write({"dir": "in", "n": 1})
    log.write({"dir": "out", "n": 2})
    # Line buffered: readable before close.
    lines = log.path.read_text().splitlines()
    assert [json.loads(line)["n"] for line in lines] == [1, 2]
    assert log.records == 2
    assert log.size_bytes == len(log.path.read_bytes())
    log.close()
    assert log.path.name == "bridge-20261128T161722Z.jsonl"


def test_a_second_log_in_the_same_second_gets_its_own_file(tmp_path):
    first = JsonlLog(tmp_path, started=STARTED)
    second = JsonlLog(tmp_path, started=STARTED)
    assert first.path != second.path
    assert second.path.name == "bridge-20261128T161722Z-1.jsonl"
    first.close()
    second.close()


def test_creates_the_folder(tmp_path):
    log = JsonlLog(tmp_path / "logs" / "deeper", started=STARTED)
    assert log.path.exists()
    log.close()


def test_a_write_error_stops_logging_without_stopping_the_bridge(tmp_path, caplog):
    log = JsonlLog(tmp_path, started=STARTED)

    class BrokenFile:
        def write(self, text):
            raise OSError("No space left on device")

    log._file = BrokenFile()
    with caplog.at_level(logging.ERROR):
        log.write({"n": 1})
        log.write({"n": 2})
    assert log.failed is True
    assert log.records == 0
    assert caplog.text.count("Logging stopped") == 1
