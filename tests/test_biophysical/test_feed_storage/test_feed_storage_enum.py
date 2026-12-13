import json
from pathlib import Path
from typing import Type
import pytest
from pytest_mock import MockerFixture
from RUFAS.biophysical.feed_storage.baleage import Baleage
from RUFAS.biophysical.feed_storage.grain import Dry, HighMoisture
from RUFAS.biophysical.feed_storage.hay import Hay, ProtectedIndoor, ProtectedTarped, ProtectedWrapped, Unprotected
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
        ("ProtectedIndoor", ProtectedIndoor),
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


def test_hay_storage_type_names_match_input_metadata_pattern() -> None:
    """The hay storage type names in the input metadata must be the same as the ones in StorageType."""
    metadata_path = Path(__file__).parents[3] / "RUFAS" / "input" / "metadata" / "properties" / "default.json"
    schema = json.loads(metadata_path.read_text(encoding="utf-8"))
    pattern = schema["feed_storage_configurations"]["hay_storage"]["properties"]["storage_type"]["pattern"]
    schema_names = set(pattern.strip("^()$").split("|"))

    enum_names = {member.name for member in StorageType if issubclass(member.value, Hay) and member.value is not Hay}

    assert schema_names == enum_names
