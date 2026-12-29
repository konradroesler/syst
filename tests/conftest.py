from pathlib import Path

import pytest
from daily_harness import World, risk_table

_COVERED: dict[str, list[str]] = {}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--risk-table", action="store_true", help="list the rows of the risk table")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "risk_row(event): triggers this row of SPEC.md's risk table")


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> None:
    if call.when == "call":
        for marker in item.iter_markers("risk_row"):
            result = "FAILED" if call.excinfo else "passed"
            _COVERED.setdefault(marker.args[0], []).append(f"{result}  {item.nodeid}")


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if not terminalreporter.config.getoption("--risk-table"):
        return
    terminalreporter.section("risk table of SPEC.md")
    for event, response in risk_table():
        terminalreporter.write_line(f"{event}\n    -> {response}")
        for line in _COVERED.get(event, ["NOT TRIGGERED"]):
            terminalreporter.write_line(f"    {line}")


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    if session.config.getoption("--risk-table") and any(
        event not in _COVERED for event, _ in risk_table()
    ):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
