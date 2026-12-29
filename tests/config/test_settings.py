import re
from pathlib import Path

import msgspec
import pytest

from trading.config.settings import AccountSettings, ExampleStrategySettings, SystemSettings, load

ROOT = Path(__file__).parents[2]
FILES: list[tuple[str, type[msgspec.Struct]]] = [
    ("system.toml", SystemSettings),
    ("account.toml", AccountSettings),
    ("strategies/example.toml", ExampleStrategySettings),
]


def edited(tmp_path: Path, name: str, pattern: str, replacement: str) -> Path:
    text, count = re.subn(pattern, replacement, (ROOT / "config" / name).read_text(), flags=re.M)
    assert count == 1
    path = tmp_path / "edited.toml"
    path.write_text(text)
    return path


@pytest.mark.parametrize(("name", "schema"), FILES)
def test_example_files_are_valid(name: str, schema: type[msgspec.Struct]) -> None:
    load(ROOT / "config" / name, schema)


@pytest.mark.parametrize(("name", "schema"), FILES)
def test_reference_documents_every_setting(name: str, schema: type[msgspec.Struct]) -> None:
    reference = (ROOT / "docs" / "settings.md").read_text()
    for field in schema.__struct_fields__:
        assert f"| `{field}` |" in reference


def test_unknown_name_is_refused(tmp_path: Path) -> None:
    path = edited(tmp_path, "account.toml", r"^allow_short = false", "allow_short = false\nx = 1")
    with pytest.raises(ValueError, match="unknown field `x`"):
        load(path, AccountSettings)


def test_missing_name_is_refused(tmp_path: Path) -> None:
    path = edited(tmp_path, "account.toml", r"^allow_short = false", "")
    with pytest.raises(ValueError, match="allow_short"):
        load(path, AccountSettings)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("capital_cap_eur", "0"),
        ("max_gross_weight", "1.01"),
        ("max_gross_weight", "-0.1"),
        ("max_effective_exposure", "3.1"),
        ("max_effective_exposure", "nan"),
        ("max_effective_exposure", "inf"),
        ("min_order_eur", "-1"),
        ("allow_short", "1"),
    ],
)
def test_bad_value_is_refused_and_named(tmp_path: Path, name: str, value: str) -> None:
    path = edited(tmp_path, "account.toml", rf"^{name} = .*$", f"{name} = {value}")
    with pytest.raises(ValueError, match=name):
        load(path, AccountSettings)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("order_time", "08:59:00"),
        ("order_time", "17:01:00"),
        ("order_time", "09:30:00"),  # not before entry_cancel_time
        ("entry_cancel_time", "09:05:00"),
        ("run_time", "2020-01-01"),
    ],
)
def test_bad_time_is_refused(tmp_path: Path, name: str, value: str) -> None:
    path = edited(tmp_path, "system.toml", rf"^{name} = .*$", f"{name} = {value}")
    with pytest.raises(ValueError, match="_time"):
        load(path, SystemSettings)
