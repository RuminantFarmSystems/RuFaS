import json
import re
from pathlib import Path
from typing import Type
import pytest
from pytest_mock import MockerFixture
from RUFAS.biophysical.feed_storage.baleage import Baleage
from RUFAS.biophysical.feed_storage.grain import Dry, HighMoisture
from RUFAS.biophysical.feed_storage.hay import Hay, ProtectedIndoors, ProtectedTarped, ProtectedWrapped, Unprotected
from RUFAS.biophysical.feed_storage.silage import Bag, Bunker, Pile
from RUFAS.biophysical.feed_storage.storage import Storage
from RUFAS.biophysical.feed_storage.feed_storage_enum import StorageType
from RUFAS.output_manager import OutputManager


@pytest.mark.parametrize("member", list(StorageType))
def test_get_storage_class_returns_enum_value(member: StorageType) -> None:
    """Each enum name maps to its underlying storage class."""
    cls = StorageType.get_storage_class(member.name)
    assert cls is member.value
    assert issubclass(cls, Storage)


@pytest.mark.parametrize(
    "input_str, expected_class",
    [
        ("Hay", Hay),
        ("ProtectedIndoor", ProtectedIndoors),
        ("ProtectedWrapped", ProtectedWrapped),
        ("Unprotected", Unprotected),
        ("ProtectedTarped", ProtectedTarped),
        ("Baleage", Baleage),
        ("Dry", Dry),
        ("HighMoisture", HighMoisture),
        ("Bunker", Bunker),
        ("Pile", Pile),
        ("Bag", Bag),
    ],
)
def test_get_storage_class_valid(input_str: str, expected_class: Type["Storage"]) -> None:
    assert StorageType.get_storage_class(input_str) is expected_class


@pytest.mark.parametrize("bad_name", ["Unknown", "pile", "BUNKER", "", "Hay "])
def test_get_storage_class_raises_for_unknown(bad_name: str, mocker: MockerFixture) -> None:
    """Invalid or case-mismatched names raise ValueError."""
    mock_add_error = mocker.patch.object(OutputManager, "add_error")
    with pytest.raises(ValueError) as exc:
        StorageType.get_storage_class(bad_name)
    mock_add_error.assert_called_once()
    assert f"Unknown storage type: {bad_name}." in str(exc.value)


def _find_storage_type_patterns(node: object) -> list[str]:
    """Collect the regex patterns of every `storage_type` property in a metadata properties tree."""
    patterns: list[str] = []
    if isinstance(node, dict):
        storage_type = node.get("storage_type")
        if isinstance(storage_type, dict) and "pattern" in storage_type:
            patterns.append(storage_type["pattern"])
        for value in node.values():
            patterns.extend(_find_storage_type_patterns(value))
    elif isinstance(node, list):
        for item in node:
            patterns.extend(_find_storage_type_patterns(item))
    return patterns


@pytest.mark.parametrize("storage_type", [ProtectedIndoors, ProtectedWrapped, ProtectedTarped, Unprotected])
def test_hay_storage_type_names_match_input_metadata_pattern(storage_type: Type["Storage"]) -> None:
    """Every hay storage type name the code accepts must also be accepted by the input metadata schema."""
    metadata_path = Path(__file__).parents[3] / "RUFAS" / "input" / "metadata" / "properties" / "default.json"
    with open(metadata_path, encoding="utf-8") as metadata_file:
        patterns = _find_storage_type_patterns(json.load(metadata_file))

    assert patterns, "expected a `storage_type` pattern in the default metadata properties"
    hay_patterns = [pattern for pattern in patterns if "Unprotected" in pattern]
    assert hay_patterns, "expected a hay `storage_type` pattern in the default metadata properties"
    for pattern in hay_patterns:
        assert re.fullmatch(pattern, next(m.name for m in StorageType if m.value is storage_type)) is not None
