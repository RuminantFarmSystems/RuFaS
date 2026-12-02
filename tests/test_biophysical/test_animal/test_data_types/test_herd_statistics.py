from copy import deepcopy
from typing import Any

import pytest

from RUFAS.biophysical.animal import animal_constants
from RUFAS.biophysical.animal.data_types.animal_types import AnimalType
from RUFAS.biophysical.animal.data_types.herd_statistics import HerdStatistics


# Explicit expectations: do not derive these from the production class.
DAILY_SCALAR_DEFAULTS: dict[str, int | float | None] = {
    "calf_num": 0,
    "heiferI_num": 0,
    "heiferII_num": 0,
    "heiferIII_num": 0,
    "cow_num": 0,
    "stillborn_calf_num": 0,
    "sold_calf_num": 0,
    "dairy_male_sold_calf_num": 0,
    "dairy_female_sold_calf_num": 0,
    "beef_sold_calf_num": 0,
    "sold_cow_low_production_num": 0,
    "bought_heifer_num": 0,
    "sold_heiferII_num": 0,
    "cow_herd_exit_num": 0,
    "sold_cow_num": 0,
    "born_calf_num": 0,
    "heiferIII_to_cow_transitions": 0,
    "multiparous_calvings": 0,
    "calves_entering_farm_system": 0,
    "calf_percent": 0.0,
    "heiferI_percent": 0.0,
    "heiferII_percent": 0.0,
    "heiferIII_percent": 0.0,
    "cow_percent": 0.0,
    "CIDR_count": 0,
    "preg_check_num_h": 0,
    "preg_check_num": 0,
    "GnRH_injection_num_h": 0,
    "GnRH_injection_num": 0,
    "PGF_injection_num_h": 0,
    "PGF_injection_num": 0,
    "ai_num_h": 0,
    "ai_num": 0,
    "semen_num_h": 0,
    "semen_num": 0,
    "ed_period_h": 0,
    "ed_period": 0,
    "open_cow_num": 0,
    "preg_cow_num": 0,
    "vwp_cow_num": 0,
    "milking_cow_num": 0,
    "dry_cow_num": 0,
    "dry_cow_percent": 0.0,
    "milking_cow_percent": 0.0,
    "preg_cow_percent": 0.0,
    "non_preg_cow_percent": 0.0,
    "avg_days_in_milk": 0.0,
    "avg_days_in_preg": 0.0,
    "avg_cow_body_weight": 0.0,
    "avg_parity_num": 0.0,
    "avg_calving_interval": 0.0,
    "avg_breeding_to_preg_time": 0.0,
    "avg_heifer_culling_age": 0.0,
    "avg_cow_culling_age": 0.0,
    "avg_mature_body_weight": 0.0,
    "acute_sale_cows_parity_1": 0,
    "acute_sale_cows_parity_2": 0,
    "acute_sale_cows_parity_3_plus": 0,
    "total_cow_removals_parity_1": 0,
    "total_cow_removals_parity_2": 0,
    "total_cow_removals_parity_3_plus": 0,
    "cow_deaths_parity_1": 0,
    "cow_deaths_parity_2": 0,
    "cow_deaths_parity_3_plus": 0,
    "fresh_cow_deaths": 0,
    "other_cow_deaths": 0,
    "sold_cow_low_production_parity_1": 0,
    "sold_cow_low_production_parity_2": 0,
    "sold_cow_low_production_parity_3_plus": 0,
    "fresh_cow_acute_sales": 0,
    "other_cow_acute_sales": 0,
    "fresh_cow_removals_parity_1": 0,
    "fresh_cow_removals_parity_2": 0,
    "fresh_cow_removals_parity_3_plus": 0,
    "other_cow_removals_parity_1": 0,
    "other_cow_removals_parity_2": 0,
    "other_cow_removals_parity_3_plus": 0,
    "fresh_cow_deaths_parity_1": 0,
    "fresh_cow_deaths_parity_2": 0,
    "fresh_cow_deaths_parity_3_plus": 0,
    "other_cow_deaths_parity_1": 0,
    "other_cow_deaths_parity_2": 0,
    "other_cow_deaths_parity_3_plus": 0,
    "daily_milk_production": 0.0,
    "herd_milk_fat_kg": 0.0,
    "herd_milk_fat_percent": 0.0,
    "herd_milk_protein_kg": 0.0,
    "herd_milk_protein_percent": 0.0,
    "milk_production_at_removal_sum": 0.0,
    "milk_production_at_removal_count": 0,
    "dcc_at_removal_sum": 0,
    "dcc_at_removal_count": 0,
    "milk_production_at_low_production_sale_avg": None,
    "days_in_milk_at_low_production_sale_avg": None,
    "parity_at_low_production_sale_avg": None,
    "days_pregnant_at_low_production_sale_avg": None,
    "average_age_at_weaning": None,
    "average_age_at_heiferII_graduation": None,
    "average_age_at_heiferIII_graduation": None,
    "average_dcc_at_removal": None,
}
PARITY_KEYS = ("1", "2", "3", "4", "5", "greater_than_5")
CULL_REASONS = (
    animal_constants.DEATH_CULL,
    animal_constants.LOW_PRODUCTION_CULL,
    animal_constants.ACUTE_SALE_CULL,
)
PARITY_DEFAULTS: dict[str, int | float] = {
    "num_cow_for_parity": 0,
    "avg_calving_to_preg_time": 0.0,
    "percent_cow_for_parity": 0.0,
    "avg_age_for_parity": 0.0,
    "avg_age_for_calving": 0.0,
}
CULL_DEFAULTS: dict[str, int | float] = {
    "cull_reason_stats": 0,
    "cull_reason_stats_percent": 0.0,
}
DEATH_DEFAULTS = {
    AnimalType.CALF: 0,
    AnimalType.HEIFER_I: 0,
    AnimalType.HEIFER_II: 0,
    AnimalType.HEIFER_III: 0,
    AnimalType.LAC_COW: 0,
    AnimalType.DRY_COW: 0,
}
HEIFER_ADG_DEFAULTS = {
    AnimalType.HEIFER_I: None,
    AnimalType.HEIFER_II: None,
    AnimalType.HEIFER_III: None,
}
RECORD_ATTRIBUTES = (
    "stillborn_calf_info",
    "sold_calves_info",
    "sold_heiferIIs_info",
    "sold_heiferIIIs_info",
    "sold_cows_info",
    "sold_and_died_cows_info",
    "milk_production_at_removal",
)
MUTABLE_DEFAULTS: dict[str, Any] = {
    **{name: dict.fromkeys(PARITY_KEYS, value) for name, value in PARITY_DEFAULTS.items()},
    **{name: dict.fromkeys(CULL_REASONS, value) for name, value in CULL_DEFAULTS.items()},
    "parity_culling_stats_range": dict.fromkeys(PARITY_KEYS, 0),
    "animals_deaths_by_stage": DEATH_DEFAULTS,
    "heifer_average_daily_gain_by_pen": {},
    "heifer_average_daily_gain_by_animal_type": HEIFER_ADG_DEFAULTS,
    **{name: [] for name in RECORD_ATTRIBUTES},
}


@pytest.fixture
def herd_statistics() -> HerdStatistics:
    """Provide a fresh herd statistics instance."""
    return HerdStatistics()


@pytest.mark.parametrize("attribute, expected", DAILY_SCALAR_DEFAULTS.items(), ids=DAILY_SCALAR_DEFAULTS)
def test_scalar_initialization(
    herd_statistics: HerdStatistics, attribute: str, expected: int | float | None
) -> None:
    """Check the default value of each daily scalar statistic."""
    assert getattr(herd_statistics, attribute) == expected


def test_herd_num_initialization(herd_statistics: HerdStatistics) -> None:
    """Check the initial total herd population."""
    assert herd_statistics.herd_num == 0


@pytest.mark.parametrize("attribute, expected", MUTABLE_DEFAULTS.items(), ids=MUTABLE_DEFAULTS)
def test_mutable_initialization(herd_statistics: HerdStatistics, attribute: str, expected: Any) -> None:
    """Check the complete initial contents of each mutable statistic."""
    assert getattr(herd_statistics, attribute) == expected


@pytest.mark.parametrize("attribute", MUTABLE_DEFAULTS)
def test_mutable_attributes_are_independent(herd_statistics: HerdStatistics, attribute: str) -> None:
    """Ensure mutable statistics are not shared between instances."""
    assert getattr(herd_statistics, attribute) is not getattr(HerdStatistics(), attribute)


@pytest.mark.parametrize("attribute, expected", DAILY_SCALAR_DEFAULTS.items(), ids=DAILY_SCALAR_DEFAULTS)
def test_reset_daily_scalar(
    herd_statistics: HerdStatistics, attribute: str, expected: int | float | None
) -> None:
    """Reset a populated daily statistic to its expected default."""
    setattr(herd_statistics, attribute, 7 if isinstance(expected, int) else 7.5)
    herd_statistics.reset_daily_stats()
    assert getattr(herd_statistics, attribute) == expected


@pytest.mark.parametrize("attribute", [name for name, value in DAILY_SCALAR_DEFAULTS.items() if value is None])
def test_reset_nullable_zero(herd_statistics: HerdStatistics, attribute: str) -> None:
    """Reset a valid zero observation to the missing-observation value."""
    setattr(herd_statistics, attribute, 0.0)
    herd_statistics.reset_daily_stats()
    assert getattr(herd_statistics, attribute) is None


def test_reset_daily_deaths(herd_statistics: HerdStatistics) -> None:
    """Reset deaths for every animal stage."""
    herd_statistics.animals_deaths_by_stage = dict.fromkeys(DEATH_DEFAULTS, 5)
    herd_statistics.reset_daily_stats()
    assert herd_statistics.animals_deaths_by_stage == DEATH_DEFAULTS


@pytest.mark.parametrize("pen_data", [{}, {"1": 1.5}, {"1": 1.5, "2": None, "3": 0.0}])
def test_reset_daily_gain_by_pen(herd_statistics: HerdStatistics, pen_data: dict[str, float | None]) -> None:
    """Reset pen gains without removing existing pen IDs."""
    herd_statistics.heifer_average_daily_gain_by_pen = pen_data.copy()
    herd_statistics.reset_daily_stats()
    assert herd_statistics.heifer_average_daily_gain_by_pen == dict.fromkeys(pen_data, None)


def test_reset_daily_gain_by_animal_type(herd_statistics: HerdStatistics) -> None:
    """Reset gain for every heifer type."""
    herd_statistics.heifer_average_daily_gain_by_animal_type = dict.fromkeys(HEIFER_ADG_DEFAULTS, 1.5)
    herd_statistics.reset_daily_stats()
    assert herd_statistics.heifer_average_daily_gain_by_animal_type == HEIFER_ADG_DEFAULTS


@pytest.mark.parametrize("attribute, expected", PARITY_DEFAULTS.items(), ids=PARITY_DEFAULTS)
def test_reset_parity(herd_statistics: HerdStatistics, attribute: str, expected: int | float) -> None:
    """Reset all parity categories while preserving their keys."""
    setattr(herd_statistics, attribute, dict.fromkeys(PARITY_KEYS, 7))
    herd_statistics.reset_parity()
    assert getattr(herd_statistics, attribute) == dict.fromkeys(PARITY_KEYS, expected)


@pytest.mark.parametrize("attribute, expected", CULL_DEFAULTS.items(), ids=CULL_DEFAULTS)
def test_reset_cull_reason_stats(herd_statistics: HerdStatistics, attribute: str, expected: int | float) -> None:
    """Reset all culling reasons while preserving their keys."""
    setattr(herd_statistics, attribute, dict.fromkeys(CULL_REASONS, 7))
    herd_statistics.reset_cull_reason_stats()
    assert getattr(herd_statistics, attribute) == dict.fromkeys(CULL_REASONS, expected)


@pytest.mark.parametrize("reset_method", ["reset_daily_stats", "reset_parity", "reset_cull_reason_stats"])
def test_reset_preserves_non_target_statistics(herd_statistics: HerdStatistics, reset_method: str) -> None:
    """Ensure each reset leaves statistics outside its scope unchanged."""
    daily_attributes = set(DAILY_SCALAR_DEFAULTS) | {
        "animals_deaths_by_stage",
        "heifer_average_daily_gain_by_pen",
        "heifer_average_daily_gain_by_animal_type",
    }
    reset_attributes = {
        "reset_daily_stats": daily_attributes,
        "reset_parity": set(PARITY_DEFAULTS),
        "reset_cull_reason_stats": set(CULL_DEFAULTS),
    }
    all_attributes = set(DAILY_SCALAR_DEFAULTS) | set(MUTABLE_DEFAULTS) | {"herd_num"}
    for attribute in all_attributes:
        value = getattr(herd_statistics, attribute)
        if isinstance(value, dict):
            value.update(dict.fromkeys(value or {"1": None}, 7))
        elif isinstance(value, list):
            value.append({"id": 1})
        else:
            setattr(herd_statistics, attribute, 7)

    preserved = {
        name: deepcopy(getattr(herd_statistics, name))
        for name in all_attributes - reset_attributes[reset_method]
    }
    getattr(herd_statistics, reset_method)()
    for attribute, expected in preserved.items():
        assert getattr(herd_statistics, attribute) == expected, attribute


@pytest.mark.parametrize("reset_method", ["reset_daily_stats", "reset_parity", "reset_cull_reason_stats"])
def test_repeated_reset(herd_statistics: HerdStatistics, reset_method: str) -> None:
    """Ensure repeated resets do not change already-reset statistics."""
    reset = getattr(herd_statistics, reset_method)
    reset()
    attributes = set(DAILY_SCALAR_DEFAULTS) | set(MUTABLE_DEFAULTS) | {"herd_num"}
    expected = {name: deepcopy(getattr(herd_statistics, name)) for name in attributes}
    reset()
    assert {name: getattr(herd_statistics, name) for name in attributes} == expected
