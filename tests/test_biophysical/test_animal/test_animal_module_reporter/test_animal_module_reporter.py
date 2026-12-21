from dataclasses import asdict
from unittest.mock import MagicMock, call
import numpy as np
from pytest_mock import MockerFixture
import pytest

from RUFAS.biophysical.animal import animal_constants
from RUFAS.biophysical.animal.animal_config import AnimalConfig
from RUFAS.biophysical.animal.animal_genetics.animal_genetics import UNITS as genetics_units
from RUFAS.biophysical.animal.animal_module_reporter import AnimalModuleReporter
from RUFAS.biophysical.animal.data_types.animal_combination import AnimalCombination
from RUFAS.biophysical.animal.data_types.animal_manure_excretions import AnimalManureExcretions
from RUFAS.biophysical.animal.data_types.animal_population import AnimalPopulationStatistics
from RUFAS.biophysical.animal.data_types.animal_events import AnimalEvents
from RUFAS.biophysical.animal.data_types.animal_typed_dicts import SoldAnimalTypedDict, StillbornCalfTypedDict
from RUFAS.biophysical.animal.data_types.animal_types import AnimalType
from RUFAS.biophysical.animal.data_types.herd_statistics import HerdStatistics
from RUFAS.biophysical.animal.data_types.milk_production import MilkProductionStatistics
from RUFAS.biophysical.animal.data_types.nutrition_data_structures import (
    NutritionSupply,
    NutritionRequirements,
    NutritionEvaluationResults,
)
from RUFAS.biophysical.animal.data_types.reproduction import HerdReproductionStatistics
from RUFAS.biophysical.animal.ration.amino_acid import EssentialAminoAcidRequirements
from RUFAS.data_structures.animal_to_manure_connection import ManureStream, PenManureData, StreamType
from RUFAS.general_constants import GeneralConstants
from RUFAS.output_manager import OutputManager
from RUFAS.rufas_time import RufasTime
from RUFAS.units import MeasurementUnits
from RUFAS.user_constants import UserConstants


@pytest.mark.parametrize(
    "calf_num, heiferI_num, heiferII_num, heiferIII_num, milking_cow_num, "
    "dry_cow_num, animals_deaths_by_stage, expected_total",
    [
        (10, 20, 30, 40, 50, 60, {"calf": 1, "heiferI": 2, "cow": 3}, 210),
        (10, 20, 30, 40, 50, 60, {}, 210),
        (10, 20, 30, 40, 50, 60, {"calf": 0, "heiferI": 0, "cow": 0}, 210),
        (0, 0, 0, 0, 0, 0, {}, 0),
    ],
)
def test_report_daily_animal_population(
    calf_num: int,
    heiferI_num: int,
    heiferII_num: int,
    heiferIII_num: int,
    milking_cow_num: int,
    dry_cow_num: int,
    animals_deaths_by_stage: dict[AnimalType, int],
    expected_total: int,
    mocker: MockerFixture,
) -> None:
    """Unit test for report_daily_animal_population()."""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    hs = HerdStatistics()
    hs.calf_num = calf_num
    hs.heiferI_num = heiferI_num
    hs.heiferII_num = heiferII_num
    hs.heiferIII_num = heiferIII_num
    hs.milking_cow_num = milking_cow_num
    hs.dry_cow_num = dry_cow_num
    hs.cow_num = milking_cow_num + dry_cow_num
    hs.animals_deaths_by_stage = animals_deaths_by_stage

    simulation_day = 42

    AnimalModuleReporter.report_daily_animal_population(hs, simulation_day)

    info_map = {
        "class": AnimalModuleReporter.__name__,
        "function": AnimalModuleReporter.report_daily_animal_population.__name__,
        "data_origin": [("AnimalManager", "daily_updates")],
        "is_daily_variable": True,
    }
    animal_info_map = {**info_map, "units": MeasurementUnits.ANIMALS}

    expected_add_variable_calls = [
        call("sim_day", simulation_day, {**info_map, "units": MeasurementUnits.SIMULATION_DAY}),
        call("num_animals", expected_total, animal_info_map),
        *[
            call(f"{animal_type}_deaths", deaths, animal_info_map)
            for animal_type, deaths in animals_deaths_by_stage.items()
        ],
        call("num_calves", calf_num, animal_info_map),
        call("num_heiferIs", heiferI_num, animal_info_map),
        call("num_heiferIIs", heiferII_num, animal_info_map),
        call("num_heiferIIIs", heiferIII_num, animal_info_map),
        call("num_lactating_cows", milking_cow_num, animal_info_map),
        call("num_dry_cows", dry_cow_num, animal_info_map),
        call("num_cows_total", milking_cow_num + dry_cow_num, animal_info_map),
    ]

    assert mock_om_add_variable.call_args_list == expected_add_variable_calls


@pytest.mark.parametrize("enabled", [True, False])
def test_report_milk_genetic_scalars(mocker: MockerFixture, enabled: bool) -> None:
    mocker.patch.object(AnimalConfig, "simulate_genetics", enabled)
    add_variable = mocker.patch.object(OutputManager(), "add_variable")
    stats = MilkProductionStatistics(1, 2, 3, 20.0, 3.0, 4.0, 5.0, 1, 800, 0, AnimalType.LAC_COW)
    for name in genetics_units:
        setattr(stats, name, np.float64(-1.23456789012345))
    stats.EBV_fat = None

    AnimalModuleReporter.report_milk([stats], 7)

    _, row, info = add_variable.call_args_list[0].args
    assert row.keys() == info["units"].keys()
    if enabled:
        assert row["EBV_fat"] is None
        for name in genetics_units.keys() - {"EBV_fat"}:
            assert type(row[name]) is float
            assert row[name] == getattr(stats, name)
        assert isinstance(stats.TBV_fat, np.float64)
    else:
        assert row.keys().isdisjoint(genetics_units)


def test_report_milk(mocker: MockerFixture) -> None:
    """Unit test for report_milk()"""
    simulation_day = 10
    AnimalConfig.simulate_genetics = True
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    milk_reports = [
        MilkProductionStatistics(
            cow_id=1,
            pen_id=1,
            days_in_milk=10,
            estimated_daily_milk_produced=88.8,
            milk_protein=12.3,
            milk_fat=3.4,
            milk_lactose=5.6,
            parity=1,
            days_born=10,
            days_in_pregnancy=10,
            animal_type=AnimalType.LAC_COW,
            TBV_fat=10.0,
            TBV_protein=10.0,
            E_permanent_fat=10.0,
            E_permanent_protein=10.0,
            E_temporary_fat=10.0,
            E_temporary_protein=10.0,
            phenotype_fat=10.0,
            phenotype_protein=10.0,
            EBV_fat=10.0,
            EBV_protein=10.0,
            ranking_index=10.0,
        ),
        MilkProductionStatistics(
            cow_id=2,
            pen_id=5,
            days_in_milk=435,
            estimated_daily_milk_produced=128.14,
            milk_protein=1.9,
            milk_fat=73,
            milk_lactose=7.9,
            parity=5,
            days_born=10,
            days_in_pregnancy=10,
            animal_type=AnimalType.LAC_COW,
            TBV_fat=10.0,
            TBV_protein=10.0,
            E_permanent_fat=10.0,
            E_permanent_protein=10.0,
            E_temporary_fat=10.0,
            E_temporary_protein=10.0,
            phenotype_fat=10.0,
            phenotype_protein=10.0,
            EBV_fat=10.0,
            EBV_protein=10.0,
            ranking_index=10.0,
        ),
        MilkProductionStatistics(
            cow_id=12345,
            pen_id=54321,
            days_in_milk=0,
            estimated_daily_milk_produced=0,
            milk_protein=0,
            milk_fat=0,
            milk_lactose=0,
            parity=2,
            days_born=10,
            days_in_pregnancy=10,
            animal_type=AnimalType.LAC_COW,
            TBV_fat=10.0,
            TBV_protein=10.0,
            E_permanent_fat=10.0,
            E_permanent_protein=10.0,
            E_temporary_fat=10.0,
            E_temporary_protein=10.0,
            phenotype_fat=10.0,
            phenotype_protein=10.0,
            EBV_fat=10.0,
            EBV_protein=10.0,
            ranking_index=10.0,
        ),
    ]

    info_map = {
        "class": AnimalModuleReporter.__name__,
        "function": AnimalModuleReporter.report_milk.__name__,
        "data_origin": [("MilkProduction", "perform_daily_milking_update")],
        "is_daily_variable": True,
        "units": MilkProductionStatistics.UNITS | MilkProductionStatistics.GENETIC_UNITS,
    }
    expected_add_variable_calls = [
        call(
            "milk_data_at_milk_update",
            {
                "cow_id": 1,
                "pen_id": 1,
                "is_milking": True,
                "days_in_milk": 10,
                "estimated_daily_milk_produced": 88.8,
                "milk_protein": 12.3,
                "milk_fat": 3.4,
                "milk_lactose": 5.6,
                "parity": 1,
                "days_born": 10,
                "days_in_pregnancy": 10,
                "simulation_day": simulation_day,
                "animal_type": AnimalType.LAC_COW.name,
                "TBV_fat": 10.0,
                "TBV_protein": 10.0,
                "E_permanent_fat": 10.0,
                "E_permanent_protein": 10.0,
                "E_temporary_fat": 10.0,
                "E_temporary_protein": 10.0,
                "phenotype_fat": 10.0,
                "phenotype_protein": 10.0,
                "EBV_fat": 10.0,
                "EBV_protein": 10.0,
                "ranking_index": 10.0,
            },
            info_map,
        ),
        call(
            "milk_data_at_milk_update",
            {
                "cow_id": 2,
                "pen_id": 5,
                "days_in_milk": 435,
                "estimated_daily_milk_produced": 128.14,
                "milk_protein": 1.9,
                "milk_fat": 73,
                "milk_lactose": 7.9,
                "parity": 5,
                "is_milking": True,
                "simulation_day": simulation_day,
                "days_born": 10,
                "days_in_pregnancy": 10,
                "animal_type": AnimalType.LAC_COW.name,
                "TBV_fat": 10.0,
                "TBV_protein": 10.0,
                "E_permanent_fat": 10.0,
                "E_permanent_protein": 10.0,
                "E_temporary_fat": 10.0,
                "E_temporary_protein": 10.0,
                "phenotype_fat": 10.0,
                "phenotype_protein": 10.0,
                "EBV_fat": 10.0,
                "EBV_protein": 10.0,
                "ranking_index": 10.0,
            },
            info_map,
        ),
        call(
            "milk_data_at_milk_update",
            {
                "cow_id": 12345,
                "pen_id": 54321,
                "days_in_milk": 0,
                "estimated_daily_milk_produced": 0,
                "milk_protein": 0,
                "milk_fat": 0,
                "milk_lactose": 0,
                "parity": 2,
                "is_milking": False,
                "simulation_day": simulation_day,
                "days_born": 10,
                "days_in_pregnancy": 10,
                "animal_type": AnimalType.LAC_COW.name,
                "TBV_fat": 10.0,
                "TBV_protein": 10.0,
                "E_permanent_fat": 10.0,
                "E_permanent_protein": 10.0,
                "E_temporary_fat": 10.0,
                "E_temporary_protein": 10.0,
                "phenotype_fat": 10.0,
                "phenotype_protein": 10.0,
                "EBV_fat": 10.0,
                "EBV_protein": 10.0,
                "ranking_index": 10.0,
            },
            info_map,
        ),
    ]

    cow_stat_info_map = {
        "class": AnimalModuleReporter.__name__,
        "function": AnimalModuleReporter.report_milk.__name__,
        "data_origin": [("AnimalModuleReporter", "report_milk")],
    }

    expected_add_variable_calls.extend(
        [
            call("fresh_cow_num", 1, {**cow_stat_info_map, "units": MeasurementUnits.ANIMALS}),
            call("cows_at_or_above_50_dim", 1, {**cow_stat_info_map, "units": MeasurementUnits.ANIMALS}),
            call(
                "average_estimated_daily_milk_produced_parity_1",
                88.8,
                {**cow_stat_info_map, "units": MeasurementUnits.LITERS},
            ),
            call("average_days_in_milk_parity_1", 10.0, {**cow_stat_info_map, "units": MeasurementUnits.DAYS}),
            call(
                "average_estimated_daily_milk_produced_parity_2",
                0.0,
                {**cow_stat_info_map, "units": MeasurementUnits.LITERS},
            ),
            call("average_days_in_milk_parity_2", 0.0, {**cow_stat_info_map, "units": MeasurementUnits.DAYS}),
            call(
                "average_estimated_daily_milk_produced_parity_3_and_above",
                128.14,
                {**cow_stat_info_map, "units": MeasurementUnits.LITERS},
            ),
            call(
                "average_days_in_milk_parity_3_and_above",
                435.0,
                {**cow_stat_info_map, "units": MeasurementUnits.DAYS},
            ),
        ]
    )

    AnimalModuleReporter.report_milk(milk_reports, simulation_day)
    assert mock_om_add_variable.call_args_list == expected_add_variable_calls


@pytest.mark.parametrize(
    "average_genetics, variable_name_prefix, simulation_day",
    [
        (
            {"TBV_fat": 1.5, "TBV_protein": 2.5, "EBV_fat": 3.5, "EBV_protein": 4.5},
            "herd",
            10,
        ),
        (
            {"TBV_fat": None, "TBV_protein": 2.5, "EBV_fat": 0.0, "EBV_protein": None},
            "cow",
            42,
        ),
        (
            {"TBV_fat": None, "TBV_protein": None},
            "heifer",
            100,
        ),
        ({}, "calf", 0),
    ],
)
def test_report_average_genetics(
    average_genetics: dict[str, float | None],
    variable_name_prefix: str,
    simulation_day: int,
    mocker: MockerFixture,
) -> None:
    """Unit test for report_average_genetics()."""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    AnimalModuleReporter.report_average_genetics(average_genetics, variable_name_prefix, simulation_day)

    mock_om_add_variable.assert_called_once_with(
        f"{variable_name_prefix}_average_genetics",
        average_genetics,
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_average_genetics.__name__,
            "units": genetics_units,
            "simulation_day": simulation_day,
            "is_daily_variable": True,
        },
    )


def test_ration_per_animal(mocker: MockerFixture) -> None:
    """Unit test for report_ration_per_animal()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    AnimalModuleReporter.report_ration_per_animal(
        pen_base_name="0_CALF",
        ration_per_animal={1: 1.1, 2: 2.2, 3: 3.3},
        total_dry_matter=6.6,
        num_animals=8,
        simulation_day=10,
    )
    mock_om_add_variable.assert_called_once_with(
        "ration_per_animal_for_0_CALF",
        {"1": 1.1, "2": 2.2, "3": 3.3, "dry_matter_intake_total": 6.6},
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_ration_per_animal.__name__,
            "simulation_day": 10,
            "is_daily_variable": True,
            "number_animals_in_pen": 8,
            "units": {
                "1": MeasurementUnits.KILOGRAMS,
                "2": MeasurementUnits.KILOGRAMS,
                "3": MeasurementUnits.KILOGRAMS,
                "dry_matter_intake_total": MeasurementUnits.KILOGRAMS,
            },
        },
    )


def test_report_nutrient_amounts(mocker: MockerFixture) -> None:
    """Unit test for report_nutrient_amounts()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    average_nutrition_supply = NutritionSupply(
        metabolizable_energy=1.1,
        maintenance_energy=2.2,
        lactation_energy=3.3,
        growth_energy=4.4,
        metabolizable_protein=5.5,
        calcium=6.6,
        phosphorus=7.7,
        dry_matter=8.8,
        wet_matter=9.9,
        ndf_supply=10.1,
        forage_ndf_supply=1.1,
        fat_supply=2.2,
        crude_protein=3.3,
        adf_supply=4.4,
        digestible_energy_supply=5.5,
        tdn_supply=6.6,
        lignin_supply=7.7,
        ash_supply=8.8,
        potassium_supply=9.9,
        starch_supply=10.1,
        byproduct_supply=1.1,
    )
    expected_reported_nutrient_amounts = {
        "dm": 8.8,
        "CP": 3.3,
        "ADF": 4.4,
        "NDF": 10.1,
        "lignin": 7.7,
        "ash": 8.8,
        "phosphorus": 7.7 * GeneralConstants.GRAMS_TO_KG,
        "potassium": 9.9,
        "N": 3.3 * UserConstants.PROTEIN_TO_NITROGEN,
        "as_fed": 9.9,
        "EE": 2.2,
        "starch": 10.1,
        "TDN": 6.6,
        "DE": 5.5,
        "calcium": 6.6 * GeneralConstants.GRAMS_TO_KG,
        "fat": 2.2 * GeneralConstants.KG_TO_GRAMS,
        "fat_percentage": 25.0,
        "forage_ndf": 1.1,
        "forage_ndf_percent": 12.5,
        "ME": 1.1,
        "NE_maintenance_and_activity": 2.2,
        "NE_lactation": 3.3,
        "NE_growth": 4.4,
        "metabolizable_protein": 5.5,
    }

    AnimalModuleReporter.report_nutrient_amounts("0_CALF", average_nutrition_supply, 10, 8)
    mock_om_add_variable.assert_called_once_with(
        "ration_nutrient_amount_for_0_CALF",
        expected_reported_nutrient_amounts,
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_nutrient_amounts.__name__,
            "simulation_day": 8,
            "is_daily_variable": True,
            "units": NutritionSupply.UNITS,
            "number_animals_in_pen": 10,
        },
    )


def test_report_average_nutrient_requirements(mocker: MockerFixture) -> None:
    """Unit test for report_average_nutrient_requirements()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    average_body_weight = 188.8
    average_milk_production_reduction = 1.1
    average_nutrition_requirements = NutritionRequirements(
        maintenance_energy=1.1,
        growth_energy=2.2,
        pregnancy_energy=3.3,
        lactation_energy=4.4,
        metabolizable_protein=5.5,
        calcium=6.6,
        phosphorus=7.7,
        process_based_phosphorus=8.8,
        dry_matter=9.9,
        activity_energy=10.1,
        essential_amino_acids=EssentialAminoAcidRequirements(
            histidine=11.1,
            isoleucine=12.2,
            leucine=13.3,
            lysine=14.4,
            methionine=15.5,
            phenylalanine=16.6,
            threonine=17.7,
            thryptophan=18.8,
            valine=19.9,
        ),
    )
    expected_reported_average_nutrient_requirements = {
        "NEmaint_requirement": 1.1,
        "NEa_requirement": 10.1,
        "NEg_requirement": 2.2,
        "NEpreg_requirement": 3.3,
        "NEl_requirement": 4.4,
        "MP_requirement": 5.5,
        "Ca_requirement": 6.6,
        "P_req": 7.7,
        "P_req_process": 8.8,
        "DMIest_requirement": 9.9,
        "avg_BW": average_body_weight,
        "avg_milk_production_reduction_pen": average_milk_production_reduction,
        "avg_essential_amino_acid_requirement": EssentialAminoAcidRequirements(
            histidine=11.1,
            isoleucine=12.2,
            leucine=13.3,
            lysine=14.4,
            methionine=15.5,
            phenylalanine=16.6,
            threonine=17.7,
            thryptophan=18.8,
            valine=19.9,
        ),
    }
    AnimalModuleReporter.report_average_nutrient_requirements(
        "0_CALF", average_nutrition_requirements, average_body_weight, average_milk_production_reduction, 10, 8
    )
    mock_om_add_variable.assert_called_once_with(
        "avg_rqmts_for_0_CALF",
        expected_reported_average_nutrient_requirements,
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_average_nutrient_requirements.__name__,
            "number_animals_in_pen": 10,
            "simulation_day": 8,
            "is_daily_variable": True,
            "units": NutritionRequirements.UNITS,
        },
    )


def test_report_average_nutrient_evaluation_results(mocker: MockerFixture) -> None:
    """Unit test for report_average_nutrient_evaluation_results()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    average_nutrition_evaluation = NutritionEvaluationResults(
        total_energy=1.1,
        maintenance_energy=1.1,
        lactation_energy=4.4,
        growth_energy=2.2,
        metabolizable_protein=5.5,
        calcium=6.6,
        phosphorus=7.7,
        dry_matter=8.8,
        ndf_percent=9.9,
        forage_ndf_percent=10.1,
        fat_percent=11.2,
    )
    expected_reported_average_nutrient_evaluation_results = {
        "total_energy_difference": 1.1,
        "maintenance_energy_difference": 1.1,
        "lactation_energy_difference": 4.4,
        "growth_energy_difference": 2.2,
        "metabolizable_protein_difference": 5.5,
        "calcium_difference": 6.6,
        "phosphorus_difference": 7.7,
        "dry_matter_difference": 8.8,
        "ndf_percent_difference": 9.9,
        "forage_ndf_percent_difference": 10.1,
        "fat_percent_difference": 11.2,
    }

    AnimalModuleReporter.report_average_nutrient_evaluation_results("0_CALF", average_nutrition_evaluation, 10)
    assert mock_om_add_variable.call_args_list == [
        call(
            "avg_eval_results_for_0_CALF",
            expected_reported_average_nutrient_evaluation_results,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_average_nutrient_evaluation_results.__name__,
                "simulation_day": 10,
                "is_daily_variable": True,
                "units": NutritionEvaluationResults.UNITS,
            },
        ),
        call(
            "avg_eval_report_for_0_CALF",
            average_nutrition_evaluation.report,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_average_nutrient_evaluation_results.__name__,
                "simulation_day": 10,
                "is_daily_variable": True,
                "units": NutritionEvaluationResults.REPORT_UNITS,
            },
        ),
    ]


def test_report_me_diet(mocker: MockerFixture) -> None:
    """Unit test for report_me_diet()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    AnimalModuleReporter.report_me_diet("0_CALF", 10, 8, 12)
    mock_om_add_variable.assert_called_once_with(
        "MEdiet_for_0_CALF",
        10,
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_me_diet.__name__,
            "number_animals_in_pen": 8,
            "simulation_day": 12,
            "is_daily_variable": True,
            "units": MeasurementUnits.MEGACALORIES,
        },
    )


def test_report_daily_herd_total_ration(mocker: MockerFixture) -> None:
    """Unit test for report_daily_herd_total_ration()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    herd_total_ration = {
        "1": 1.1,
        "2": 2.2,
        "3": 3.3,
        "4": 4.4,
        "5": 5.5,
        "6": 6.6,
    }
    units = {key: MeasurementUnits.KILOGRAMS for key in herd_total_ration.keys()}
    AnimalModuleReporter.report_daily_herd_total_ration(herd_total_ration, 10)
    mock_om_add_variable.assert_called_once_with(
        "ration_daily_feed_total_across_pens",
        herd_total_ration,
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_daily_herd_total_ration.__name__,
            "simulation_day": 10,
            "is_daily_variable": True,
            "units": units,
        },
    )


def test_report_daily_ration_per_pen(mocker: MockerFixture) -> None:
    """Unit test for report_daily_ration_per_pen()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    pen_ration = {
        "1": 1.1,
        "2": 2.2,
        "3": 3.3,
    }

    AnimalModuleReporter.report_daily_ration_per_pen("0", "CALF", pen_ration, 10)

    mock_om_add_variable.assert_called_once_with(
        "ration_daily_feed_totals_for_pen_0_CALF",
        pen_ration,
        {
            "class": AnimalModuleReporter.__name__,
            "function": AnimalModuleReporter.report_daily_ration_per_pen.__name__,
            "simulation_day": 10,
            "is_daily_variable": True,
            "units": {key: MeasurementUnits.KILOGRAMS for key in pen_ration.keys()},
        },
    )


def test_report_enteric_methane_emission(mocker: MockerFixture) -> None:
    """Unit test for report_enteric_methane_emission()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    emission = {"pen1": 1000.0}

    AnimalModuleReporter.report_enteric_methane_emission(emission)

    mock_om_add_variable.assert_called_once()


def test_report_manure_streams_key_error(mocker: MockerFixture) -> None:
    """Unit test for report_manure_streams() when the input has the wrong key"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    mock_om_add_error = mocker.patch.object(om, "add_error")

    manure_stream = ManureStream(
        water=1.1,
        ammoniacal_nitrogen=2.2,
        nitrogen=3.3,
        phosphorus=4.4,
        potassium=5.5,
        ash=6.6,
        non_degradable_volatile_solids=7.7,
        degradable_volatile_solids=8.8,
        total_solids=66.6,
        volume=9.9,
        methane_production_potential=10.1,
        pen_manure_data=PenManureData(
            num_animals=8,
            manure_deposition_surface_area=23.3,
            animal_combination=AnimalCombination.CALF,
            pen_type="",
            manure_urine_mass=1.1,
            manure_urine_nitrogen=2.2,
            stream_type=StreamType.GENERAL,
            total_bedding_mass=3.3,
            total_bedding_volume=4.4,
        ),
        bedding_non_degradable_volatile_solids=10,
    )
    manure_streams = {
        "stream_1": manure_stream,
    }
    manure_stream_dict = asdict(manure_stream)
    manure_stream_dict["total_volatile_solids"] = manure_stream.total_volatile_solids
    manure_stream_dict["mass"] = manure_stream.mass
    manure_stream_dict["total_bedding_mass"] = manure_stream.pen_manure_data.total_bedding_mass
    manure_stream_dict["total_bedding_volume"] = manure_stream.pen_manure_data.total_bedding_volume

    original_manure_stream_units = ManureStream.MANURE_STREAM_UNITS.copy()
    del ManureStream.MANURE_STREAM_UNITS["mass"]

    with pytest.raises(ValueError):
        AnimalModuleReporter.report_manure_streams(manure_streams, 10)

        mock_om_add_error.assert_called_once_with(
            "Manure Stream Keys Error",
            f"Expected keys: {set(original_manure_stream_units.keys())}, "
            f"received: {set(manure_stream_dict.keys())}.",
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_manure_streams.__name__,
                "data_origin": [("HerdManager", "daily_routines")],
                "simulation_day": 10,
            },
        )
        mock_om_add_variable.assert_not_called()
    ManureStream.MANURE_STREAM_UNITS = original_manure_stream_units


def test_report_manure_streams_stream_type_error(mocker: MockerFixture) -> None:
    """Unit test for report_manure_streams() when the input has the wrong data type."""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    mock_om_add_error = mocker.patch.object(om, "add_error")
    manure_streams = {
        "stream_1": MagicMock(),
        "stream_2": MagicMock(),
        "stream_3": MagicMock(),
        "stream_4": MagicMock(),
    }

    with pytest.raises(ValueError):
        AnimalModuleReporter.report_manure_streams(manure_streams, 10)

        mock_om_add_error.assert_called_once_with(
            "Manure Stream Type Error",
            "This function requires either a ManureStream instance or a dictionary.",
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_manure_streams.__name__,
                "data_origin": [("HerdManager", "daily_routines")],
                "simulation_day": 10,
            },
        )
        mock_om_add_variable.assert_not_called()


def test_report_manure_streams_no_pen_manure(mocker: MockerFixture) -> None:
    """Unit test for report_manure_streams() when the input has no pen manure data."""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    mock_om_add_error = mocker.patch.object(om, "add_error")

    manure_stream = ManureStream(
        water=1.1,
        ammoniacal_nitrogen=2.2,
        nitrogen=3.3,
        phosphorus=4.4,
        potassium=5.5,
        ash=6.6,
        non_degradable_volatile_solids=7.7,
        degradable_volatile_solids=8.8,
        total_solids=66.6,
        volume=9.9,
        methane_production_potential=10.1,
        pen_manure_data=None,
        bedding_non_degradable_volatile_solids=10,
    )
    manure_streams = {
        "stream_1": manure_stream,
    }

    with pytest.raises(ValueError):
        AnimalModuleReporter.report_manure_streams(manure_streams, 10)
    mock_om_add_variable.assert_not_called()
    mock_om_add_error.assert_called_once()


def test_report_manure_streams(mocker: MockerFixture) -> None:
    """Unit test for report_manure_streams()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    manure_streams = {
        "stream_1": ManureStream(
            water=1.1,
            ammoniacal_nitrogen=2.2,
            nitrogen=3.3,
            phosphorus=4.4,
            potassium=5.5,
            ash=6.6,
            non_degradable_volatile_solids=7.7,
            degradable_volatile_solids=8.8,
            total_solids=66.6,
            volume=9.9,
            methane_production_potential=10.1,
            pen_manure_data=PenManureData(
                num_animals=8,
                manure_deposition_surface_area=23.3,
                animal_combination=AnimalCombination.CALF,
                pen_type="",
                manure_urine_mass=1.1,
                manure_urine_nitrogen=2.2,
                stream_type=StreamType.GENERAL,
                total_bedding_mass=3.3,
                total_bedding_volume=4.4,
            ),
            bedding_non_degradable_volatile_solids=10.0,
        ),
        "stream_2": ManureStream(
            water=1.1,
            ammoniacal_nitrogen=2.2,
            nitrogen=3.3,
            phosphorus=4.4,
            potassium=5.5,
            ash=6.6,
            non_degradable_volatile_solids=7.7,
            degradable_volatile_solids=8.8,
            total_solids=66.6,
            volume=9.9,
            methane_production_potential=10.1,
            pen_manure_data=PenManureData(
                num_animals=8,
                manure_deposition_surface_area=23.3,
                animal_combination=AnimalCombination.CALF,
                pen_type="",
                manure_urine_mass=1.1,
                manure_urine_nitrogen=2.2,
                stream_type=StreamType.GENERAL,
                total_bedding_mass=3.3,
                total_bedding_volume=4.4,
            ),
            bedding_non_degradable_volatile_solids=10,
        ),
        "stream_3": ManureStream(
            water=2.1,
            ammoniacal_nitrogen=3.2,
            nitrogen=4.3,
            phosphorus=5.4,
            potassium=6.5,
            ash=7.6,
            non_degradable_volatile_solids=8.7,
            degradable_volatile_solids=9.8,
            total_solids=77.7,
            volume=10.9,
            methane_production_potential=11.1,
            pen_manure_data=PenManureData(
                num_animals=12,
                manure_deposition_surface_area=33.3,
                animal_combination=AnimalCombination.GROWING,
                pen_type="",
                manure_urine_mass=2.1,
                manure_urine_nitrogen=3.2,
                stream_type=StreamType.GENERAL,
                total_bedding_mass=3.3,
                total_bedding_volume=4.4,
            ),
            bedding_non_degradable_volatile_solids=10,
        ),
        "stream_4": ManureStream(
            water=3.1,
            ammoniacal_nitrogen=4.2,
            nitrogen=5.3,
            phosphorus=6.4,
            potassium=7.5,
            ash=8.6,
            non_degradable_volatile_solids=9.7,
            degradable_volatile_solids=10.8,
            total_solids=88.8,
            volume=11.9,
            methane_production_potential=12.1,
            pen_manure_data=PenManureData(
                num_animals=16,
                manure_deposition_surface_area=43.3,
                animal_combination=AnimalCombination.CLOSE_UP,
                pen_type="",
                manure_urine_mass=3.1,
                manure_urine_nitrogen=4.2,
                stream_type=StreamType.GENERAL,
                total_bedding_mass=3.3,
                total_bedding_volume=4.4,
            ),
            bedding_non_degradable_volatile_solids=10,
        ),
    }

    AnimalModuleReporter.report_manure_streams(manure_streams, 10)

    assert mock_om_add_variable.call_count == 17 * len(manure_streams)


def test_report_manure_excretions(mocker: MockerFixture) -> None:
    """Unit test for report_manure_excretions() without in-simulation padding."""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    dummy_manure_excretion_data = AnimalManureExcretions(
        urea=1.1,
        urine=2.2,
        urine_nitrogen=3.3,
        manure_nitrogen=4.4,
        manure_total_ammoniacal_nitrogen=5.5,
        manure_mass=6.6,
        total_solids=7.7,
        degradable_volatile_solids=8.8,
        non_degradable_volatile_solids=9.9,
        phosphorus=5.5,
        phosphorus_fraction=6.6,
        potassium=7.7,
    )
    manure_excretions_by_pen: dict[str, AnimalManureExcretions] = {
        "0_CALF": dummy_manure_excretion_data,
        "1_GROWING": dummy_manure_excretion_data,
        "2_CLOSEUP": dummy_manure_excretion_data,
        "3_LAC_COW": dummy_manure_excretion_data,
    }

    AnimalModuleReporter.report_manure_excretions(manure_excretions_by_pen, 10)

    assert mock_om_add_variable.call_count == 13 * len(manure_excretions_by_pen)


def test_report_herd_statistics_data(mocker: MockerFixture) -> None:
    """Unit test for report_herd_statistics_data().

    Verifies that every expected variable name is reported with the correct value
    drawn from HerdStatistics, and that the total call count is correct when no
    per-pen heifer ADG entries are present.
    """
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    hs = HerdStatistics()

    # Set distinct non-zero values so each assertion catches a wrong-field mapping.
    hs.sold_cow_low_production_num = 1
    hs.bought_heifer_num = 2
    hs.sold_heiferII_num = 3
    hs.cow_herd_exit_num = 4
    hs.sold_cow_num = 5
    hs.GnRH_injection_num_h = 6
    hs.GnRH_injection_num = 7
    hs.PGF_injection_num = 8
    hs.PGF_injection_num_h = 9
    hs.ai_num = 10
    hs.ai_num_h = 11
    hs.preg_check_num = 12
    hs.preg_check_num_h = 13
    hs.ed_period_h = 14
    hs.ed_period = 15
    hs.sold_calf_num = 16
    hs.born_calf_num = 17
    hs.stillborn_calf_num = 18
    hs.dairy_male_sold_calf_num = 24
    hs.dairy_female_sold_calf_num = 25
    hs.beef_sold_calf_num = 26
    hs.daily_milk_production = 100.0
    hs.herd_milk_fat_percent = 3.5
    hs.herd_milk_fat_kg = 3.6
    hs.herd_milk_protein_kg = 3.7
    hs.herd_milk_protein_percent = 3.8
    hs.open_cow_num = 19
    hs.vwp_cow_num = 20
    hs.preg_cow_num = 21
    hs.milking_cow_num = 22
    hs.dry_cow_num = 23
    hs.avg_days_in_milk = 120.0
    hs.avg_days_in_preg = 90.0
    hs.avg_cow_body_weight = 650.0
    hs.avg_parity_num = 2.5
    hs.avg_calving_interval = 400.0
    hs.avg_breeding_to_preg_time = 55.0
    hs.avg_heifer_culling_age = 800.0
    hs.avg_cow_culling_age = 1500.0
    hs.avg_mature_body_weight = 700.0
    hs.num_cow_for_parity = {"1": 10, "2": 8, "3": 6, "4": 4, "5": 2, "greater_than_5": 1}
    hs.avg_calving_to_preg_time = {"1": 50.0, "2": 55.0, "3": 60.0, "4": 65.0, "5": 70.0, "greater_than_5": 75.0}
    hs.avg_age_for_calving = {"1": 730, "2": 740, "3": 750, "4": 760, "5": 770, "greater_than_5": 780}
    hs.heifer_average_daily_gain_by_animal_type = {
        AnimalType.HEIFER_I: 0.8,
        AnimalType.HEIFER_II: 0.9,
        AnimalType.HEIFER_III: 1.0,
    }
    hs.heiferIII_to_cow_transitions = 24
    hs.acute_sale_cows_parity_1 = 25
    hs.acute_sale_cows_parity_2 = 26
    hs.acute_sale_cows_parity_3_plus = 27

    hs.total_cow_removals_parity_1 = 28
    hs.total_cow_removals_parity_2 = 29
    hs.total_cow_removals_parity_3_plus = 30

    hs.cow_deaths_parity_1 = 31
    hs.cow_deaths_parity_2 = 32
    hs.cow_deaths_parity_3_plus = 33

    hs.milk_production_at_removal = []

    simulation_day = 42

    AnimalModuleReporter.report_herd_statistics_data(hs, simulation_day)

    assert mock_om_add_variable.call_count == 104

    # Build lookup: variable_name → value from actual calls
    reported = {c.args[0]: c.args[1] for c in mock_om_add_variable.call_args_list}

    # --- event counts ---
    assert reported["sold_cow_low_production_num"] == 1
    assert reported["bought_heifer_num"] == 2
    assert reported["sold_heiferII_num"] == 3
    assert reported["cow_herd_exit_num"] == 4
    assert reported["sold_cow_num"] == 5
    assert reported["GnRH_injection_num_h"] == 6
    assert reported["GnRH_injection_num"] == 7
    assert reported["PGF_injection_num"] == 8
    assert reported["PGF_injection_num_h"] == 9
    assert reported["ai_num"] == 10
    assert reported["ai_num_h"] == 11
    assert reported["preg_check_num"] == 12
    assert reported["preg_check_num_h"] == 13
    assert reported["num_heiferII_in_ed_period"] == 14
    assert reported["num_cow_in_ed_period"] == 15
    assert reported["sold_calf_num"] == 16
    assert reported["born_calf_num"] == 17
    assert reported["stillborn_calf_num"] == 18
    assert reported["dairy_male_sold_calf_num"] == 24
    assert reported["dairy_female_sold_calf_num"] == 25
    assert reported["beef_sold_calf_num"] == 26

    # --- milk ---
    assert reported["daily_milk_production"] == pytest.approx(100.0)
    assert reported["herd_milk_fat_percent"] == pytest.approx(3.5)
    assert reported["herd_milk_fat_kg"] == pytest.approx(3.6)
    assert reported["herd_milk_protein_kg"] == pytest.approx(3.7)
    assert reported["herd_milk_protein_percent"] == pytest.approx(3.8)

    # --- cow status ---
    assert reported["open_cow_num"] == 19
    assert reported["vwp_cow_num"] == 20
    assert reported["preg_cow_num"] == 21
    assert reported["milking_cow_num"] == 22
    assert reported["dry_cow_num"] == 23

    # --- averages ---
    assert reported["avg_days_in_milk"] == pytest.approx(120.0)
    assert reported["avg_days_in_preg"] == pytest.approx(90.0)
    assert reported["avg_cow_body_weight"] == pytest.approx(650.0)
    assert reported["avg_parity_num"] == pytest.approx(2.5)
    assert reported["avg_calving_interval"] == pytest.approx(400.0)
    assert reported["avg_breeding_to_preg_time"] == pytest.approx(55.0)
    assert reported["avg_heifer_culling_age"] == pytest.approx(800.0)
    assert reported["avg_cow_culling_age"] == pytest.approx(1500.0)
    assert reported["avg_mature_body_weight"] == pytest.approx(700.0)

    # --- simulation day ---
    assert reported["simulation_day"] == simulation_day

    # --- parity counts ---
    assert reported["num_cow_for_parity_1"] == 10
    assert reported["num_cow_for_parity_2"] == 8
    assert reported["num_cow_for_parity_3"] == 6
    assert reported["num_cow_for_parity_4"] == 4
    assert reported["num_cow_for_parity_5"] == 2
    assert reported["num_cow_for_parity_greater_than_5"] == 1

    # --- calving-to-pregnancy times ---
    assert reported["calving_to_preg_time_1"] == pytest.approx(50.0)
    assert reported["calving_to_preg_time_2"] == pytest.approx(55.0)
    assert reported["calving_to_preg_time_3"] == pytest.approx(60.0)
    assert reported["calving_to_preg_time_4"] == pytest.approx(65.0)
    assert reported["calving_to_preg_time_5"] == pytest.approx(70.0)
    assert reported["calving_to_preg_time_greater_than_5"] == pytest.approx(75.0)

    # --- average age at calving ---
    assert reported["avg_age_for_calving_1"] == 730
    assert reported["avg_age_for_calving_2"] == 740
    assert reported["avg_age_for_calving_3"] == 750
    assert reported["avg_age_for_calving_4"] == 760
    assert reported["avg_age_for_calving_5"] == 770
    assert reported["avg_age_for_calving_greater_than_5"] == 780

    # --- heifer ADG by animal type ---
    assert reported["heiferI_average_daily_gain"] == pytest.approx(0.8)
    assert reported["heiferII_average_daily_gain"] == pytest.approx(0.9)
    assert reported["heiferIII_average_daily_gain"] == pytest.approx(1.0)

    assert reported["num_heiferIII_to_cow_transitions"] == 24

    assert reported["acute_sale_cows_parity_1"] == 25
    assert reported["acute_sale_cows_parity_2"] == 26
    assert reported["acute_sale_cows_parity_3_plus"] == 27

    assert reported["total_cow_removals_parity_1"] == 28
    assert reported["total_cow_removals_parity_2"] == 29
    assert reported["total_cow_removals_parity_3_plus"] == 30

    assert reported["cow_deaths_parity_1"] == 31
    assert reported["cow_deaths_parity_2"] == 32
    assert reported["cow_deaths_parity_3_plus"] == 33


def test_report_herd_statistics_data_with_pen_heifer_adg(mocker: MockerFixture) -> None:
    """Unit test for report_herd_statistics_data() when heifer ADG by pen is populated.

    Verifies that one add_variable call is made per pen entry and that the correct
    variable name and value are used for each pen.
    """
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    hs = HerdStatistics()
    hs.heifer_average_daily_gain_by_pen = {"3": 1.1, "7": 0.95}

    AnimalModuleReporter.report_herd_statistics_data(hs, 1)

    assert mock_om_add_variable.call_count == 106

    reported = {c.args[0]: c.args[1] for c in mock_om_add_variable.call_args_list}
    assert reported["heifer_average_daily_gain_in_pen_3"] == pytest.approx(1.1)
    assert reported["heifer_average_daily_gain_in_pen_7"] == pytest.approx(0.95)


def test_report_daily_reproduction_statistics(mocker: MockerFixture) -> None:
    """Unit test for report_daily_reproduction_statistics()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    daily_stats = HerdReproductionStatistics(
        total_num_successful_conceptions=5,
        heifer_num_successful_conceptions=2,
        cow_num_successful_conceptions=3,
    )
    AnimalModuleReporter.report_daily_reproduction_statistics(daily_stats, 10)

    info_map = {
        "class": AnimalModuleReporter.__name__,
        "function": AnimalModuleReporter.report_daily_reproduction_statistics.__name__,
        "data_origin": [("HerdManager", "daily_update")],
        "units": MeasurementUnits.CONCEPTIONS,
    }
    assert mock_om_add_variable.call_count == 4
    mock_om_add_variable.assert_any_call("num_successful_conceptions", 5, info_map)
    mock_om_add_variable.assert_any_call("heiferII_num_successful_conceptions", 2, info_map)
    mock_om_add_variable.assert_any_call("cow_num_successful_conceptions", 3, info_map)


def test_report_daily_pen_total(mocker: MockerFixture) -> None:
    """Unit test for report_daily_pen_total()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    AnimalModuleReporter.report_daily_pen_total("1", "GROWING", 8, 10)
    info_map = {
        "class": AnimalModuleReporter.__name__,
        "function": AnimalModuleReporter.report_daily_pen_total.__name__,
        "units": MeasurementUnits.ANIMALS,
        "simulation_day": 10,
        "is_daily_variable": True,
    }
    mock_om_add_variable.assert_called_once_with("number_of_animals_in_pen_1_GROWING", 8, info_map)


def test_report_sold_animal_information(mocker: MockerFixture) -> None:
    """Unit test for report_sold_animal_information()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    herd_statistics = HerdStatistics()
    herd_statistics.sold_calves_info = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="Calf",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=2,
            animal_type="Calf",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=3,
            animal_type="Calf",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
    ]
    herd_statistics.sold_heiferIIs_info = [
        SoldAnimalTypedDict(
            id=4,
            animal_type="HeiferII",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=5,
            animal_type="HeiferII",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=6,
            animal_type="HeiferII",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
    ]
    herd_statistics.sold_heiferIIIs_info = [
        SoldAnimalTypedDict(
            id=7,
            animal_type="HeiferIII",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=8,
            animal_type="HeiferIII",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=9,
            animal_type="HeiferIII",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
    ]
    herd_statistics.sold_and_died_cows_info = [
        SoldAnimalTypedDict(
            id=10,
            animal_type="LacCow",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason=animal_constants.ACUTE_SALE_CULL,
            days_in_milk=18,
            parity=2,
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=11,
            animal_type="LacCow",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason=animal_constants.DEATH_CULL,
            days_in_milk=88,
            parity=1,
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=12,
            animal_type="DryCow",
            sold_at_day=123,
            body_weight=456.78,
            cull_reason=animal_constants.ACUTE_SALE_CULL,
            days_in_milk=0,
            parity=3,
            genetic_history="",
        ),
    ]

    AnimalModuleReporter.report_sold_animal_information(herd_statistics)
    assert mock_om_add_variable.call_count == 11 * 8


def test_report_stillborn_calves_information(mocker: MockerFixture) -> None:
    """Unit test for report_stillborn_calves_information()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    total_days = 188
    stillborn_calves = [
        StillbornCalfTypedDict(id=1, stillborn_day=0, birth_weight=23.3),
        StillbornCalfTypedDict(id=2, stillborn_day=0, birth_weight=23.3),
        StillbornCalfTypedDict(id=3, stillborn_day=0, birth_weight=23.3),
        StillbornCalfTypedDict(id=4, stillborn_day=1, birth_weight=23.3),
        StillbornCalfTypedDict(id=5, stillborn_day=5, birth_weight=23.3),
        StillbornCalfTypedDict(id=6, stillborn_day=7, birth_weight=23.3),
        StillbornCalfTypedDict(id=7, stillborn_day=18, birth_weight=23.3),
        StillbornCalfTypedDict(id=8, stillborn_day=23, birth_weight=23.3),
        StillbornCalfTypedDict(id=9, stillborn_day=23, birth_weight=23.3),
        StillbornCalfTypedDict(id=10, stillborn_day=188, birth_weight=23.3),
    ]
    AnimalModuleReporter.report_stillborn_calves_information(stillborn_calves, "stillborn_calves", total_days)
    mock_om_add_variable.assert_has_calls(
        [
            call(
                "stillborn_calves_first_stillborn_event",
                0,
                {
                    "class": AnimalModuleReporter.__name__,
                    "function": AnimalModuleReporter.report_stillborn_calves_information.__name__,
                    "units": MeasurementUnits.SIMULATION_DAY,
                },
            ),
            call(
                "stillborn_calves_last_stillborn_event",
                188,
                {
                    "class": AnimalModuleReporter.__name__,
                    "function": AnimalModuleReporter.report_stillborn_calves_information.__name__,
                    "units": MeasurementUnits.SIMULATION_DAY,
                },
            ),
        ]
    )
    assert mock_om_add_variable.call_count == 2 + (total_days + 1) * 2


def test_report_sold_animal_information_sort_by_sell_day(mocker: MockerFixture) -> None:
    """Unit test for report_sold_animal_information_sort_by_sell_day()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    total_days = 188
    sold_animals = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="Calf",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=2,
            animal_type="Calf",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=3,
            animal_type="HeiferI",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=4,
            animal_type="HeiferI",
            sold_at_day=1,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=5,
            animal_type="HeiferII",
            sold_at_day=5,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=6,
            animal_type="HeiferIII",
            sold_at_day=7,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=7,
            animal_type="HeiferIII",
            sold_at_day=18,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=8,
            animal_type="HeiferIII",
            sold_at_day=23,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=9,
            animal_type="LacCow",
            sold_at_day=23,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk=10,
            parity=2,
            genetic_history="",
        ),
        SoldAnimalTypedDict(
            id=10,
            animal_type="DryCow",
            sold_at_day=23,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk=0,
            parity=1,
            genetic_history="",
        ),
    ]
    AnimalModuleReporter.report_sold_animal_information_sort_by_sell_day(sold_animals, "dummy", total_days)
    mock_om_add_variable.assert_has_calls(
        [
            call(
                "dummy_first_sell_event",
                1,
                {
                    "class": AnimalModuleReporter.__name__,
                    "function": AnimalModuleReporter.report_sold_animal_information_sort_by_sell_day.__name__,
                    "units": MeasurementUnits.SIMULATION_DAY,
                },
            ),
            call(
                "dummy_last_sell_event",
                23,
                {
                    "class": AnimalModuleReporter.__name__,
                    "function": AnimalModuleReporter.report_sold_animal_information_sort_by_sell_day.__name__,
                    "units": MeasurementUnits.SIMULATION_DAY,
                },
            ),
        ]
    )
    assert mock_om_add_variable.call_count == 2 + (total_days + 1) * 2


def test_report_305_day_milk_yield(mocker: MockerFixture) -> None:
    """Unit test for report_305_day_milk_yield()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")

    AnimalModuleReporter.report_305_day_milk_yield(101.11, 98.5, 102.25, 104.75)

    assert mock_om_add_variable.call_args_list == [
        call(
            "milk_305_day_yield_herd_mean",
            101.11,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_305_day_milk_yield.__name__,
                "data_origin": [("MilkProduction", "perform_daily_milking_update")],
                "is_daily_variable": True,
                "units": MeasurementUnits.KILOGRAMS,
            },
        ),
        call(
            "milk_305_day_yield_l1_mean",
            98.5,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_305_day_milk_yield.__name__,
                "data_origin": [("MilkProduction", "perform_daily_milking_update")],
                "is_daily_variable": True,
                "units": MeasurementUnits.KILOGRAMS,
            },
        ),
        call(
            "milk_305_day_yield_l2_mean",
            102.25,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_305_day_milk_yield.__name__,
                "data_origin": [("MilkProduction", "perform_daily_milking_update")],
                "is_daily_variable": True,
                "units": MeasurementUnits.KILOGRAMS,
            },
        ),
        call(
            "milk_305_day_yield_l3plus_mean",
            104.75,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter.report_305_day_milk_yield.__name__,
                "data_origin": [("MilkProduction", "perform_daily_milking_update")],
                "is_daily_variable": True,
                "units": MeasurementUnits.KILOGRAMS,
            },
        ),
    ]


def test_report_end_of_simulation_empty_sold_animal_info(mocker: MockerFixture) -> None:
    """Unit test for report_end_of_simulation() with no sold animals"""
    mock_report_sold_animal_information = mocker.patch.object(AnimalModuleReporter, "report_sold_animal_information")
    mock_report_sold_animal_information_sort_by_sell_day = mocker.patch.object(
        AnimalModuleReporter, "report_sold_animal_information_sort_by_sell_day"
    )
    mock_report_stillborn_calves_information = mocker.patch.object(
        AnimalModuleReporter, "report_stillborn_calves_information"
    )
    mock_record_animal_events = mocker.patch.object(AnimalModuleReporter, "_record_animal_events")
    mock_record_heiferIIs_conception_rate = mocker.patch.object(
        AnimalModuleReporter, "_record_heiferIIs_conception_rate"
    )
    mock_record_cows_conception_rate = mocker.patch.object(AnimalModuleReporter, "_record_cows_conception_rate")

    AnimalModuleReporter.report_end_of_simulation(
        herd_statistics := HerdStatistics(),
        herd_reproduction_statistics := HerdReproductionStatistics(),
        mock_time := MagicMock(auto_spec=RufasTime),
        {},
        {},
        {},
    )

    mock_report_sold_animal_information.assert_called_once_with(herd_statistics)
    empty_sold_animals = [
        {
            "id": 0,
            "animal_type": "",
            "sold_at_day": 0,
            "body_weight": 0.0,
            "cull_reason": None,
            "days_in_milk": 0,
            "parity": 0,
            "genetic_history": "",
        }
    ]
    assert mock_report_sold_animal_information_sort_by_sell_day.call_args_list == [
        call(empty_sold_animals, report_name, mock_time.simulation_day)
        for report_name in ["sold_calves", "heiferII", "heiferIII", "sold_and_died_cows", "sold_cows"]
    ]
    mock_report_stillborn_calves_information.assert_called_once_with(
        [{"stillborn_day": 0, "birth_weight": 0}], "stillborn_calves", mock_time.simulation_day
    )
    assert mock_record_animal_events.call_args_list == [
        call({}, mock_time.simulation_day),
        call({}, mock_time.simulation_day),
    ]
    mock_record_heiferIIs_conception_rate.assert_called_once_with(herd_reproduction_statistics)
    mock_record_cows_conception_rate.assert_called_once_with(herd_reproduction_statistics)


def test_report_end_of_simulation(mocker: MockerFixture) -> None:
    """Unit test for report_end_of_simulation()"""
    mock_report_sold_animal_information = mocker.patch.object(AnimalModuleReporter, "report_sold_animal_information")
    mock_report_sold_animal_information_sort_by_sell_day = mocker.patch.object(
        AnimalModuleReporter, "report_sold_animal_information_sort_by_sell_day"
    )
    mock_report_stillborn_calves_information = mocker.patch.object(
        AnimalModuleReporter, "report_stillborn_calves_information"
    )
    mock_record_animal_events = mocker.patch.object(AnimalModuleReporter, "_record_animal_events")
    mock_record_heiferIIs_conception_rate = mocker.patch.object(
        AnimalModuleReporter, "_record_heiferIIs_conception_rate"
    )
    mock_record_cows_conception_rate = mocker.patch.object(AnimalModuleReporter, "_record_cows_conception_rate")

    herd_statistics = HerdStatistics()
    herd_statistics.sold_calves_info = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="Calf",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        )
    ]
    herd_statistics.sold_heiferIIs_info = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="Heifer",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        )
    ]
    herd_statistics.sold_heiferIIIs_info = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="Heifer",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        )
    ]
    herd_statistics.sold_cows_info = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="LacCow",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        )
    ]
    herd_statistics.sold_and_died_cows_info = [
        SoldAnimalTypedDict(
            id=1,
            animal_type="LacCow",
            sold_at_day=0,
            body_weight=23.3,
            cull_reason="NA",
            days_in_milk="NA",
            parity="NA",
            genetic_history="",
        )
    ]
    herd_statistics.stillborn_calf_info = [StillbornCalfTypedDict(id=1, stillborn_day=0, birth_weight=68.8)]

    AnimalModuleReporter.report_end_of_simulation(
        herd_statistics,
        herd_reproduction_statistics := HerdReproductionStatistics(),
        mock_time := MagicMock(auto_spec=RufasTime),
        {},
        {},
        {},
    )

    mock_report_sold_animal_information.assert_called_once_with(herd_statistics)
    assert mock_report_sold_animal_information_sort_by_sell_day.call_args_list == [
        call(sold_animals, report_name, mock_time.simulation_day)
        for sold_animals, report_name in [
            (herd_statistics.sold_calves_info, "sold_calves"),
            (herd_statistics.sold_heiferIIs_info, "heiferII"),
            (herd_statistics.sold_heiferIIIs_info, "heiferIII"),
            (herd_statistics.sold_and_died_cows_info, "sold_and_died_cows"),
            (herd_statistics.sold_cows_info, "sold_cows"),
        ]
    ]
    mock_report_stillborn_calves_information.assert_called_once_with(
        herd_statistics.stillborn_calf_info, "stillborn_calves", mock_time.simulation_day
    )
    assert mock_record_animal_events.call_args_list == [
        call({}, mock_time.simulation_day),
        call({}, mock_time.simulation_day),
    ]
    mock_record_heiferIIs_conception_rate.assert_called_once_with(herd_reproduction_statistics)
    mock_record_cows_conception_rate.assert_called_once_with(herd_reproduction_statistics)


def test__record_animal_events(mocker: MockerFixture) -> None:
    """Unit test for _record_animal_events()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    dummy_event = AnimalEvents()
    animal_events_by_id = {
        "CALF_1": dummy_event,
        "HEIFER_I_2": dummy_event,
        "HEIFER_II_3": dummy_event,
        "HEIFER_III_4": dummy_event,
        "LAC_COW_5": dummy_event,
        "DRY_COW_6": dummy_event,
    }

    AnimalModuleReporter._record_animal_events(animal_events_by_id, 123)

    assert mock_om_add_variable.call_args_list == [
        call(
            f"{prefix}_day_{123}",
            event_str,
            {
                "class": AnimalModuleReporter.__name__,
                "function": AnimalModuleReporter._record_animal_events.__name__,
                "units": MeasurementUnits.UNITLESS,
            },
        )
        for prefix, event_str in animal_events_by_id.items()
    ]


def test_record_heiferIIs_conception_rate(mocker: MockerFixture) -> None:
    """Unit test for record_heiferIIs_conception_rate()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    AnimalModuleReporter._record_heiferIIs_conception_rate(HerdReproductionStatistics())
    assert mock_om_add_variable.call_count == 12


def test_record_cows_conception_rate(mocker: MockerFixture) -> None:
    """Unit test for record_heiferIIs_conception_rate()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    AnimalModuleReporter._record_cows_conception_rate(HerdReproductionStatistics())
    assert mock_om_add_variable.call_count == 3


def test_report_animal_population_statistics(mocker: MockerFixture) -> None:
    """Unit test for record_heiferIIs_conception_rate()"""
    om = OutputManager()
    mock_om_add_variable = mocker.patch.object(om, "add_variable")
    AnimalModuleReporter.report_animal_population_statistics(
        "dummy_prefix",
        AnimalPopulationStatistics(
            breed={"HO"},
            number_of_calves=1,
            number_of_heiferIs=2,
            number_of_heiferIIs=3,
            number_of_heiferIIIs=4,
            number_of_cows=5,
            number_of_replacement_heiferIIIS=6,
            number_of_lactating_cows=2,
            number_of_dry_cows=3,
            number_of_parity_1_cows=1,
            number_of_parity_2_cows=1,
            number_of_parity_3_cows=1,
            number_of_parity_4_cows=1,
            number_of_parity_5_cows=1,
            number_of_parity_6_or_more_cows=0,
            average_calf_age=1.1,
            average_heiferI_age=2.2,
            average_heiferII_age=3.3,
            average_heiferIII_age=4.4,
            average_cow_age=5.5,
            average_replacement_age=6.6,
            calf_age_distribution={"0-1": 1, "1-2": 2, "2-3": 3, "3-4": 4, "4-5": 5},
            heiferI_age_distribution={"0-1": 1, "1-2": 2, "2-3": 3, "3-4": 4, "4-5": 5},
            heiferII_age_distribution={"0-1": 1, "1-2": 2, "2-3": 3, "3-4": 4, "4-5": 5},
            heiferIII_age_distribution={"0-1": 1, "1-2": 2, "2-3": 3, "3-4": 4, "4-5": 5},
            cow_age_distribution={"0-1": 1, "1-2": 2, "2-3": 3, "3-4": 4, "4-5": 5},
            replacement_age_distribution={"0-1": 1, "1-2": 2, "2-3": 3, "3-4": 4, "4-5": 5},
            average_calf_body_weight=1.1,
            average_heiferI_body_weight=2.2,
            average_heiferII_body_weight=3.3,
            average_heiferIII_body_weight=4.4,
            average_cow_body_weight=5.5,
            average_replacement_body_weight=6.6,
            average_cow_days_in_pregnancy=7.7,
            average_cow_days_in_milk=8.8,
            average_cow_parity=9.9,
            average_cow_calving_interval=10.1,
        ),
    )
    assert mock_om_add_variable.call_count == 61
