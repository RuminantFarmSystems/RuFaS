from collections import defaultdict
from datetime import date, timedelta
import math
from typing import Any

from RUFAS.biophysical.animal import animal_constants
from RUFAS.biophysical.animal.animal import Animal
from RUFAS.biophysical.animal.animal_config import AnimalConfig
from RUFAS.biophysical.animal.animal_genetics.animal_genetics import Genetics
from RUFAS.biophysical.animal.animal_grouping_scenarios import AnimalGroupingScenario
from RUFAS.biophysical.animal.animal_module_constants import AnimalModuleConstants
from RUFAS.biophysical.animal.animal_module_reporter import AnimalModuleReporter
from RUFAS.biophysical.animal.data_types.animal_enums import AnimalStatus, RemovalRiskParityGroup, Sex
from RUFAS.biophysical.animal.calf_retention_policy import CalfRetentionPolicy
from RUFAS.biophysical.animal.data_types.animal_events import AnimalEvents
from RUFAS.biophysical.animal.data_types.animal_population import AnimalPopulation
from RUFAS.biophysical.animal.data_types.animal_typed_dicts import (
    NewBornCalfValuesTypedDict,
    SoldAnimalTypedDict,
    StillbornCalfTypedDict,
)
from RUFAS.biophysical.animal.data_types.herd_statistics import HerdStatistics
from RUFAS.biophysical.animal.data_types.animal_types import AnimalType
from RUFAS.biophysical.animal.data_types.daily_routines_output import DailyRoutinesOutput
from RUFAS.biophysical.animal.data_types.daily_herd_updates import DailyHerdUpdates
from RUFAS.biophysical.animal.data_types.milk_production import MilkProductionStatistics
from RUFAS.biophysical.animal.data_types.repro_protocol_enums import ReproStateEnum
from RUFAS.biophysical.animal.data_types.reproduction import HerdReproductionStatistics
from RUFAS.biophysical.animal.data_types.semen_type import SemenType
from RUFAS.biophysical.animal.herd_factory import HerdFactory
from RUFAS.biophysical.animal.milk.lactation_curve import LactationCurve
from RUFAS.biophysical.animal.milk.milk_production import MilkProduction
from RUFAS.biophysical.animal.nutrients.nutrition_supply_calculator import NutritionSupplyCalculator
from RUFAS.biophysical.animal.pen import Pen
from RUFAS.biophysical.animal.ration.calf_ration_manager import CalfMilkType, CalfRationManager, WHOLE_MILK_ID
from RUFAS.biophysical.animal.ration.ration_manager import RationManager
from RUFAS.current_day_conditions import CurrentDayConditions
from RUFAS.biophysical.animal.data_types.animal_manure_excretions import AnimalManureExcretions
from RUFAS.data_structures.animal_to_manure_connection import ManureStream
from RUFAS.data_structures.feed_storage_to_animal_connection import (
    Feed,
    IdealFeeds,
    RequestedFeed,
    NutrientStandard,
    RUFAS_ID,
    AdvancePurchaseAllowance,
    TotalInventory,
)
from RUFAS.biophysical.animal.data_types.animal_combination import AnimalCombination
from RUFAS.general_constants import GeneralConstants
from RUFAS.input_manager import InputManager
from RUFAS.output_manager import OutputManager
from RUFAS.rufas_time import RufasTime
from RUFAS.units import MeasurementUnits
from RUFAS.util import Utility
from RUFAS.weather import Weather


class HerdManager:
    """
    Manager class for the animal herd.

    Parameters
    ----------
    weather : Weather
        instance of the Weather class
    time : RufasTime
        instance of the RufasTime class
    is_ration_defined_by_user : bool
        True if user-defined rations are used for the herd, otherwise false.
    available_feeds : list[Feed]
        Nutrition information of feeds available to formulate animals rations with.

    Attributes
    ----------
    ANIMAL_GROUPING_SCENARIO : AnimalGroupingScenario
        Animal grouping strategy used to assign animals to pens.
    DEFAULT_NUM_STALLS_BY_COMBINATION : dict[AnimalCombination, int]
        Default number of stalls assigned to each animal grouping
        combination.
    calves : list[Animal]
        Animals currently classified as calves.
    heiferIs : list[Animal]
        Animals currently classified as heifer I.
    heiferIIs : list[Animal]
        Animals currently classified as heifer II.
    heiferIIIs : list[Animal]
        Animals currently classified as heifer III.
    cows : list[Animal]
        Animals currently classified as lactating or dry cows.
    replacement_market : list[Animal]
        Replacement animals available for purchase into the herd.
    heifers_sold : list[Animal]
        Heifers removed from the herd through sale.
    cows_culled : list[Animal]
        Cows removed from the herd through culling.
    all_pens : list[Pen]
        All pens used to house animals in the simulation.
    animal_to_pen_id_map : dict[int, int]
        Mapping of animal identifier to assigned pen identifier.
    herd_statistics : HerdStatistics
        Herd-level statistics tracked throughout the simulation.
    herd_reproduction_statistics : HerdReproductionStatistics
        Herd-level reproductive performance statistics.
    adjustment_period : int
        Number of simulation days between herd size adjustment evaluations, (simulation days).
    selling_threshold : int | float
        Herd size threshold above which animals may be sold.
    buying_threshold : int | float
        Herd size threshold below which replacement animals may be purchased.
    cull_eligibility_minimum_days_in_milk : int | float
        Minimum days in milk a cow must have reached to be eligible for a low production cull,
        (simulation days). Protects fresh cows from being sold.
    cull_eligibility_maximum_days_carried_calf : int | float
        Maximum days carrying a calf (days in pregnancy) a cow may have to remain eligible for an
        low production cull, (simulation days). Protects late-pregnant cows from being sold.
    cull_ranking_criteria : str
        Attribute used to rank eligible cows when selecting which to sell for a low production cull.
        One of ``"milk"`` (daily milk production) or ``"305_day_milk"`` (305-day milk yield); the
        lowest-ranked eligible cows are sold first.
    housing : dict[str, Any]
        Housing configuration information for the herd.
    pasture_concentrate : dict[str, Any]
        Pasture and concentrate feeding configuration data.
    is_ration_defined_by_user : bool
        Whether user-defined rations are used instead of formulated rations.
    advance_purchase_allowance : AdvancePurchaseAllowance
        Feed purchase constraints used for advance feed planning.
    formulation_interval : int
        Number of simulation days between ration reformulations, (simulation days).

    """

    DEFAULT_NUM_STALLS_BY_COMBINATION = {
        AnimalCombination.CALF: AnimalModuleConstants.DEFAULT_NUM_STALLS_FOR_CALF_PEN,
        AnimalCombination.GROWING: AnimalModuleConstants.DEFAULT_NUM_STALLS_FOR_GROWING_PEN,
        AnimalCombination.CLOSE_UP: AnimalModuleConstants.DEFAULT_NUM_STALLS_FOR_CLOSE_UP_PEN,
        AnimalCombination.LAC_COW: AnimalModuleConstants.DEFAULT_NUM_STALLS_FOR_LAC_COW_PEN,
        AnimalCombination.GROWING_AND_CLOSE_UP: AnimalModuleConstants.DEFAULT_NUM_STALLS_FOR_GROWING_AND_CLOSE_UP_PEN,
    }
    ANIMAL_GROUPING_SCENARIO: AnimalGroupingScenario

    @classmethod
    def set_animal_grouping_scenario(cls, scenario: AnimalGroupingScenario) -> None:
        """
        Sets the animal grouping scenario to the given scenario.

        Parameters
        ----------
        scenario : AnimalGroupingScenario
                The scenario to set the animal grouping scenario to.

        """

        cls.ANIMAL_GROUPING_SCENARIO = scenario

    def __init__(
        self,
        weather: Weather,
        time: RufasTime,
        is_ration_defined_by_user: bool,
        available_feeds: list[Feed],
    ) -> None:
        """
        Initializes the pens and the animal herd in the simulation with data from user inputs.
        """
        self.im = InputManager()
        self.om = OutputManager()
        config_data: dict[str, Any] = self.im.get_data("config")
        animal_config_data: dict[str, Any] = self.im.get_data("animal")

        AnimalConfig.initialize_animal_config()

        LactationCurve.set_lactation_parameters(time)
        MilkProduction.set_milk_quality(
            AnimalConfig.milk_fat_percent, AnimalConfig.true_protein_percent, AnimalModuleConstants.MILK_LACTOSE
        )

        self.calves: list[Animal] = []
        self.heiferIs: list[Animal] = []
        self.heiferIIs: list[Animal] = []
        self.heiferIIIs: list[Animal] = []
        self.cows: list[Animal] = []
        self.replacement_market: list[Animal] = []

        self.heifers_sold: list[Animal] = []
        self.cows_culled: list[Animal] = []

        self.all_pens: list[Pen] = []
        self.animal_to_pen_id_map: dict[int, int] = {}

        self.set_animal_grouping_scenario(AnimalGroupingScenario.CALF__GROWING__CLOSE_UP__LACCOW)

        self.herd_statistics = HerdStatistics()
        self.herd_statistics.herd_num = animal_config_data["herd_information"]["herd_num"]
        self.adjustment_period = animal_config_data["herd_information"]["herd_size_adjustment_period"]
        self.selling_threshold = animal_config_data["herd_information"]["herd_size_sell_threshold"]
        self.buying_threshold = animal_config_data["herd_information"]["herd_size_buy_threshold"]
        management_decisions = animal_config_data["animal_config"]["management_decisions"]
        self.cull_eligibility_minimum_days_in_milk = management_decisions["cull_eligibility_minimum_days_in_milk"]
        self.cull_eligibility_maximum_days_carried_calf = management_decisions[
            "cull_eligibility_maximum_days_carried_calf"
        ]
        self.cull_ranking_criteria = management_decisions["cull_ranking_criteria"]
        self.calf_retention_policy = CalfRetentionPolicy()
        self.herd_reproduction_statistics = HerdReproductionStatistics()
        self.daily_herd_reproduction_statistics = HerdReproductionStatistics()

        self.housing = animal_config_data["housing"]
        self.pasture_concentrate = animal_config_data["pasture_concentrate"]

        self.is_ration_defined_by_user = is_ration_defined_by_user
        ration_feed_config = self.im.get_data("feed")
        if self.is_ration_defined_by_user:
            RationManager.set_user_defined_rations(ration_feed_config)
            RationManager.set_user_defined_ration_tolerance(ration_feed_config)
            RationManager.set_intake_options(ration_feed_config)
        else:
            RationManager.set_ration_feeds(ration_feed_config)
        RationManager.maximum_ration_reformulation_attempts = animal_config_data["ration"][
            "maximum_ration_reformulation_attempts"
        ]
        self.set_milk_type_in_calf_ration_manager()
        self._max_daily_feeds: dict[RUFAS_ID, float] = {}

        feeds: list[dict[str, int | float]] = self.im.get_data("feed.feeds")

        purchase_allowances = [
            {
                "purchased_feed": feed["feed_type"],
                "runtime_purchase_allowance": feed["runtime_purchase_allowance"],
                "advance_purchase_allowance": feed["advance_purchase_allowance"],
                "planning_cycle_allowance": feed["planning_cycle_allowance"],
            }
            for feed in feeds
        ]

        sorted_purchased_allowances = sorted(purchase_allowances, key=lambda x: x["purchased_feed"])
        self.advance_purchase_allowance = AdvancePurchaseAllowance(sorted_purchased_allowances)

        self.formulation_interval = animal_config_data["ration"]["formulation_interval"]
        nutrient_standard = NutrientStandard(config_data["nutrient_standard"])
        Animal.set_nutrient_standard(nutrient_standard)
        NutritionSupplyCalculator.nutrient_standard = nutrient_standard

        self.initialize_pens(animal_config_data["pen_information"])

        herd_population = HerdFactory.post_animal_population
        if herd_population is None:
            self.om.add_error(
                "Herd population is None",
                "Expected there to be a herd and got None from HerdFactory.",
                info_map={
                    "class": self.__class__.__name__,
                    "function": "__init__",
                },
            )
            raise RuntimeError("Herd population has not been initialized.")
        self.calves, self.heiferIs, self.heiferIIs, self.heiferIIIs, self.cows, self.replacement_market = (
            herd_population.calves,
            herd_population.heiferIs,
            herd_population.heiferIIs,
            herd_population.heiferIIIs,
            herd_population.cows,
            herd_population.replacement,
        )
        pregnant_animals = [animal for animal in (self.heiferIIs + self.heiferIIIs + self.cows) if animal.is_pregnant]
        self._initialize_pregnancy_for_pregnant_animals_entering_the_herd(pregnant_animals, time)

        self.allocate_animals_to_pens(time.simulation_day)
        self.initialize_nutrient_requirements(weather, time, available_feeds)

    @property
    def animals_by_type(self) -> dict[AnimalType, list[Animal]]:
        """
        Group animals by type.

        Returns
        -------
        dict[AnimalType, list[Animal]]
            A dictionary where each key corresponds to an `AnimalType` enum and
            each value is a list of `Animal` objects belonging to that type.

        """
        return {
            AnimalType.CALF: self.calves,
            AnimalType.HEIFER_I: self.heiferIs,
            AnimalType.HEIFER_II: self.heiferIIs,
            AnimalType.HEIFER_III: self.heiferIIIs,
            AnimalType.LAC_COW: [cow for cow in self.cows if cow.is_milking],
            AnimalType.DRY_COW: [cow for cow in self.cows if not cow.is_milking],
        }

    @property
    def animals_by_combination(self) -> dict[AnimalCombination, list[Animal]]:
        """
        Group animals by combination.

        Returns
        -------
        dict[AnimalCombination, list[Animal]]
            A dictionary where the keys are instances of `AnimalCombination`, and
            the values are lists of `Animal` instances belonging to the corresponding
            combination.

        """
        animals_by_combination = defaultdict(list)
        for animal in [
            *self.calves,
            *self.heiferIs,
            *self.heiferIIs,
            *self.heiferIIIs,
            *self.cows,
        ]:
            animal_combination = self.ANIMAL_GROUPING_SCENARIO.find_animal_combination(animal)
            animals_by_combination[animal_combination].append(animal)
        return animals_by_combination

    @property
    def pens_by_animal_combination(self) -> dict[AnimalCombination, list[Pen]]:
        """
        Group a list of pens by animal combination.

        Returns
        -------
        dict[AnimalCombination, list[Pen]]
            Dictionary of pens grouped by animal combination.

        """

        pen_group_by_animal_combination = defaultdict(list)
        for pen in self.all_pens:
            pen_group_by_animal_combination[pen.animal_combination].append(pen)
        return pen_group_by_animal_combination

    @property
    def phosphorus_concentration_by_animal_class(self) -> dict[AnimalType, float]:
        """
        Retrieves the phosphorus concentration for each animal type.

        Returns
        -------
        dict[AnimalType, float]
            A dictionary mapping each animal type to its corresponding phosphorus concentration. If the total body
            weight of an animal class is zero, the phosphorus concentration is set to 0.0 for that class.

        Notes
        -----
        These variables are the P concentrations of each class of animal. They are calculated daily and are used when an
        animal is added to the herd, whether by birth or replacement herd purchase. They  are calculated by dividing the
        total P in the animals of the class by the total body weight of the animals, on a per-animal basis.

        """
        phosphorus_concentration_by_animal_class: dict[AnimalType, float] = {
            animal_type: 0.0 for animal_type in AnimalType
        }

        for animal_type in AnimalType:
            animals = self.animals_by_type[animal_type]
            total_phosphorus = sum(
                [animal.nutrients.total_phosphorus_in_animal * GeneralConstants.GRAMS_TO_KG for animal in animals]
            )
            total_body_weight = sum([animal.body_weight for animal in animals])
            phosphorus_concentration_by_animal_class[animal_type] = (
                total_phosphorus / total_body_weight if total_body_weight > 0 else 0.0
            )

        return phosphorus_concentration_by_animal_class

    @property
    def heiferII_events_by_id(self) -> dict[str, AnimalEvents]:
        """
        Returns a dictionary that maps unique identifiers for HeiferII objects to their corresponding events.

        The unique identifier for each HeiferII object is a combination of its `animal_type.name` and `id`.

        Returns
        -------
        dict[str, AnimalEvents]
            A dictionary where each key is the unique identifier of a HeiferII,
            and the value is the string representation of the events associated with that HeiferII.

        """
        return {f"{heiferII.animal_type.name}_{heiferII.id}": heiferII.events for heiferII in self.heiferIIs}

    @property
    def cow_events_by_id(self) -> dict[str, AnimalEvents]:
        """
        Returns a dictionary that maps unique identifiers for Cow objects to their corresponding events.

        The unique identifier for each Cow object is a combination of its `animal_type.name` and `id`.

        Returns
        -------
        dict[str, AnimalEvents]
            A dictionary where each key is the unique identifier of a Cow,
            and the value is the string representation of the events associated with that Cow.

        """
        return {f"{cow.animal_type.name}_{cow.id}": cow.events for cow in self.cows}

    @property
    def daily_milk_report(self) -> list[MilkProductionStatistics]:
        """
        Returns a list of MilkProductionStatistics for all cows in the herd.

        Returns
        -------
        list[MilkProductionStatistics]
            A list of MilkProductionStatistics for all cows.

        """
        return [cow.milk_statistics for cow in self.cows]

    @staticmethod
    def _get_cow_lactation_number(cow: Animal) -> int:
        """Returns the current lactation number for a cow."""
        if hasattr(cow, "reproduction") and hasattr(cow.reproduction, "calves"):
            return cow.reproduction.calves
        return cow.calves

    @staticmethod
    def _average_305_day_milk_yield_for_cows(cows: list[Animal]) -> float:
        """Returns the mean 305-day milk yield for the provided cohort of cows."""
        if not cows:
            return 0.0

        return sum(cow.milk_production.milk_305_day_yield for cow in cows) / len(cows)

    @property
    def average_l1_305_day_milk_yield(self) -> float:
        """Returns the mean 305-day milk yield for cows in lactation 1."""
        return self._average_305_day_milk_yield_for_cows(
            [cow for cow in self.cows if self._get_cow_lactation_number(cow) == 1]
        )

    @property
    def average_l2_305_day_milk_yield(self) -> float:
        """Returns the mean 305-day milk yield for cows in lactation 2."""
        return self._average_305_day_milk_yield_for_cows(
            [cow for cow in self.cows if self._get_cow_lactation_number(cow) == 2]
        )

    @property
    def average_l3_plus_305_day_milk_yield(self) -> float:
        """Returns the mean 305-day milk yield for cows in lactation 3 or greater."""
        return self._average_305_day_milk_yield_for_cows(
            [cow for cow in self.cows if self._get_cow_lactation_number(cow) >= 3]
        )

    @property
    def all_animals(self) -> list[Animal]:
        """
        Retrieve a combined list of all animals in the herd.

        Returns
        -------
        list[Animal]
            A list of all animals, including calves, heiferIs, heiferIIs, heiferIIIs,
            and cows.

        """
        return [*self.calves, *self.heiferIs, *self.heiferIIs, *self.heiferIIIs, *self.cows]

    @property
    def animal_genetic_history_by_id(self) -> dict[int, str]:
        """
        Retrieve a dict of genetic histories for all animals in the herd by id.

        Returns
        -------
        dict[int, str]
            A dict of genetic histories for all animals by id.

        """
        return {animal.id: str(animal.genetic_history) for animal in self.all_animals}

    def collect_daily_feed_request(self) -> RequestedFeed:
        """
        Collects total amount of feeds needed for all animals on the current day.

        Returns
        -------
        dict[RUFAS_ID, float]
            Mapping of the feed ID's requested to the amounts of feed (kg dry matter).

        """
        total_requested_feed = RequestedFeed({})
        for pen in self.all_pens:
            total_requested_feed += RequestedFeed(pen.ration) * len(pen.animals_in_pen)

        return total_requested_feed

    def print_herd_snapshot(self, txt: str) -> None:
        """
        Prints a formatted snapshot of the herd, showing the current count of
        different categories of cattle such as calves, heifer groups, and cows.

        Parameters
        ----------
        txt : str
            A descriptive prefix to the snapshot summary, typically used to
            identify the context or timestamp of the snapshot.

        """
        print(
            f"{txt}\tcalves: {len(self.calves)}\t"
            f"heiferIs: {len(self.heiferIs)}\t"
            f"heiferIIs: {len(self.heiferIIs)}\t"
            f"heiferIIIs: {len(self.heiferIIIs)}\t"
            f"cows: {len(self.cows)}\t"
        )

    def _reset_daily_statistics(self) -> None:
        """Reset the daily herd statistics."""
        self.herd_statistics.reset_daily_stats()
        self.herd_statistics.reset_parity()
        self.herd_statistics.reset_cull_reason_stats()

    def _update_stillborn_calf_statistics(self, stillborn_calves: list[Animal]) -> None:
        """Updates the statistic regarding the stillborn calves."""
        self.herd_statistics.stillborn_calf_num += len(stillborn_calves)
        self.herd_statistics.stillborn_calf_info += [
            StillbornCalfTypedDict(
                id=calf.id,
                stillborn_day=calf.stillborn_day if calf.stillborn_day is not None else 0,
                birth_weight=calf.birth_weight,
            )
            for calf in stillborn_calves
        ]

    def _update_sold_animal_statistics(
        self,
        sold_newborn_calves: list[Animal],
        sold_heiferIIs: list[Animal],
        sold_and_died_cows: list[Animal],
    ) -> None:
        """Call the corresponding functions to update the statistics for sold animals"""
        self._update_sold_and_died_cow_statistics(sold_and_died_cows)
        self._update_sold_heiferII_statistics(sold_heiferIIs)
        self._update_sold_newborn_calf_statistics(sold_newborn_calves)

    def _perform_daily_routines_for_animals(
        self, time: RufasTime, animals: list[Animal]
    ) -> tuple[list[Animal], list[Animal], list[Animal], list[Animal], list[Animal]]:
        """Perform daily routines for a given list of animals."""
        graduated_animals: list[Animal] = []
        sold_animals: list[Animal] = []
        stillborn_newborn_calves: list[Animal] = []
        sold_newborn_calves: list[Animal] = []
        newborn_calves: list[Animal] = []

        animal_ranking_indexes: list[float] | None = None
        if (
            AnimalConfig.simulate_genetics
            and AnimalConfig.selective_repro_strategy
            and AnimalConfig.ranking_method == "genetic"
            and all([(animal.animal_type == AnimalType.HEIFER_II or animal.animal_type.is_cow) for animal in animals])
        ):
            animal_ranking_indexes = [
                animal.genetics.ranking_index
                for animal in animals
                if animal.is_eligible_for_breeding and animal.genetics is not None
            ]

        for animal in animals:
            animal_daily_routines_output: DailyRoutinesOutput = animal.daily_routines(time, animal_ranking_indexes)
            self.herd_reproduction_statistics += animal_daily_routines_output.herd_reproduction_statistics
            self.daily_herd_reproduction_statistics += animal_daily_routines_output.herd_reproduction_statistics
            if animal_daily_routines_output.animal_status == AnimalStatus.DEAD:
                self.herd_statistics.animals_deaths_by_stage[animal.animal_type] += 1
            if animal_daily_routines_output.animal_status == AnimalStatus.LIFE_STAGE_CHANGED:
                graduated_animals.append(animal)
                if animal_daily_routines_output.newborn_calf_config is not None:
                    newborn_calf = self._create_newborn_calf(
                        animal_daily_routines_output.newborn_calf_config, time=time
                    )
                    if newborn_calf.stillborn:
                        stillborn_newborn_calves.append(newborn_calf)
                    elif newborn_calf.sold:
                        sold_newborn_calves.append(newborn_calf)
                    else:
                        newborn_calves.append(newborn_calf)
                    self._update_genetic_values_at_lactation_start(animal, time)
            elif animal_daily_routines_output.animal_status in [AnimalStatus.DEAD, AnimalStatus.SOLD]:
                sold_animals.append(animal)
            animal.update_genetic_history(simulation_day=time.simulation_day)
        return (graduated_animals, sold_animals, stillborn_newborn_calves, newborn_calves, sold_newborn_calves)

    def _calculate_annual_risk_by_parity(
        self,
        herd_annual_risk: float,
        event_fractions_by_parity: dict[RemovalRiskParityGroup, float],
        parity_group_fractions: dict[RemovalRiskParityGroup, float],
    ) -> dict[RemovalRiskParityGroup, float]:
        """
        Converts a whole-herd annual risk into an annual risk for each parity group.

        Parameters
        ----------
        herd_annual_risk : float
            Annual risk of the event for the whole cow herd, (unitless).
        event_fractions_by_parity : dict[RemovalRiskParityGroup, float]
            Fractions of all events that come from each parity group, keyed by :class:`RemovalRiskParityGroup`,
            (unitless).
        parity_group_fractions : dict[RemovalRiskParityGroup, float]
            Fractions of the cow herd currently in each parity group, keyed by :class:`RemovalRiskParityGroup`,
            (unitless).

        Returns
        -------
        dict[RemovalRiskParityGroup, float]
            Annual risk of the event for a cow in each of the ``ONE``, ``TWO``, and ``THREE_PLUS``
            parity groups, (unitless). A parity group with no cows is assigned a risk of 0.

        Notes
        -----
        The expected number of events coming from parity group ``p`` is
        ``herd_annual_risk * event_fractions_by_parity[p] * N``, spread over the
        ``parity_group_fractions[p] * N`` cows in that group, so the per-cow risk for the group is
        ``herd_annual_risk * event_fractions_by_parity[p] / parity_group_fractions[p]``.
        """
        annual_risk_by_parity: dict[RemovalRiskParityGroup, float] = {
            RemovalRiskParityGroup.ONE: 0.0,
            RemovalRiskParityGroup.TWO: 0.0,
            RemovalRiskParityGroup.THREE_PLUS: 0.0,
        }
        for parity in annual_risk_by_parity:
            if parity_group_fractions[parity] > 0:
                annual_risk_by_parity[parity] = (
                    herd_annual_risk * event_fractions_by_parity[parity] / parity_group_fractions[parity]
                )
        return annual_risk_by_parity

    def _process_daily_removals(self, animals: list[Animal], time: RufasTime) -> tuple[list[Animal], list[Animal]]:
        """
        Assess daily removal risk for each cow and collect those removed.

        Computes the fresh fraction and the 1st, 2nd, and 3rd+ parity group fractions across all
        cows in the herd, converts the whole-herd annual death and acute-sale risks into annual
        risks for each parity group, then randomly determines death and acute sale for every cow in
        ``animals`` via :meth:`Animal.assess_and_schedule_removal`. Non-cow animals are skipped.

        Parameters
        ----------
        animals : list of Animal objects.
            Animals to assess on the current day.
        time : RufasTime
            Current simulation time, passed through to the per-animal risk assessment.

        Returns
        -------
        tuple[list[Animal], list[Animal]]
            A ``(sold_cows, dead_cows)`` pair listing the cows selected for acute sale
            and the cows selected to die, respectively.
        """
        sold_cows: list[Animal] = []
        dead_cows: list[Animal] = []

        all_cows = [animal for animal in self.all_animals if animal.animal_type.is_cow]
        num_cows = len(all_cows)
        if num_cows == 0:
            return sold_cows, dead_cows

        fresh_cow_count = sum(cow.is_fresh for cow in all_cows)
        fresh_cow_fraction = fresh_cow_count / num_cows

        parity_group_counts = {
            RemovalRiskParityGroup.ONE: 0,
            RemovalRiskParityGroup.TWO: 0,
            RemovalRiskParityGroup.THREE_PLUS: 0,
        }
        for cow in all_cows:
            parity_group_counts[cow.parity_index] += 1
        parity_group_fractions: dict[RemovalRiskParityGroup, float] = {
            parity: count / num_cows for parity, count in parity_group_counts.items()
        }

        annual_death_risk_by_parity = self._calculate_annual_risk_by_parity(
            AnimalConfig.annual_death_probability, AnimalConfig.parity_death_distribution, parity_group_fractions
        )
        annual_acute_sale_risk_by_parity = self._calculate_annual_risk_by_parity(
            animal_constants.ACUTE_SALE_FRACTION * AnimalConfig.annual_sale_probability,
            AnimalConfig.parity_sale_distribution,
            parity_group_fractions,
        )

        for animal in animals:
            if animal.animal_type.is_cow:
                animal.assess_and_schedule_removal(
                    fresh_cow_fraction, annual_death_risk_by_parity, annual_acute_sale_risk_by_parity, time
                )
                if animal.sold:
                    sold_cows.append(animal)
                if animal.dead:
                    dead_cows.append(animal)
                    self.herd_statistics.animals_deaths_by_stage[animal.animal_type] += 1
        return sold_cows, dead_cows

    def _update_genetic_values_at_lactation_start(self, animal: Animal, time: RufasTime) -> None:
        """
        Updates the genetic values of an animal at the start of a new lactation.

        Parameters
        ----------
        animal : Animal
            The animal whose genetic values are to be updated at lactation start.
        time : RufasTime
            RufasTime object containing the current date of the simulation, used to
            derive the animal's birth year.

        Notes
        -----
        If genetics simulation is disabled, the method returns without making any changes. Otherwise, the animal's
        genetic values are recalculated using the animal's birth year, type, parity, and the mean true breeding values
        (TBV) for fat and protein across the current cow group.

        """
        if AnimalConfig.simulate_genetics and animal.genetics is not None:
            birth_year = Utility.back_track_birth_date(animal.days_born, time.current_date).year
            mean_tbv_fat, mean_tbv_protein = Genetics.calculate_average_tbv(
                [cow.genetics for cow in self.cows if cow.genetics is not None]
            )
            animal.genetics.recalculate_values_at_lactation_start(
                birth_year=birth_year,
                animal_type=animal.animal_type,
                parity=animal.calves,
                group_specific_TBV_fat_mean=mean_tbv_fat,
                group_specific_TBV_protein_mean=mean_tbv_protein,
            )
        else:
            return

    def _update_herd_structure(
        self,
        graduated_animals: list[Animal],
        newborn_calves: list[Animal],
        newly_added_animals: list[Animal],
        removed_animals: list[Animal],
        available_feeds: list[Feed],
        current_day_conditions: CurrentDayConditions,
        simulation_day: int,
    ) -> None:
        """Call the corresponding functions to update the herd structure and reassign animals to new pens."""
        self._handle_graduated_animals(graduated_animals, available_feeds, current_day_conditions, simulation_day)
        self._handle_newly_added_animals(newborn_calves, available_feeds, current_day_conditions, simulation_day)
        self._handle_newly_added_animals(newly_added_animals, available_feeds, current_day_conditions, simulation_day)

        for removed_animal in removed_animals:
            self._remove_animal_from_pen_and_id_map(removed_animal)

    def _process_daily_herd_updates(self, time: RufasTime) -> DailyHerdUpdates:
        """Run daily routines for all animal groups and collect herd-level updates."""
        daily_herd_updates = DailyHerdUpdates()
        animal_groups = [
            ("calves", self.calves),
            ("heiferIs", self.heiferIs),
            ("heiferIIs", self.heiferIIs),
            ("heiferIIIs", self.heiferIIIs),
            ("cows", self.cows),
        ]

        for animal_group_name, animals in animal_groups:
            (
                group_graduated_animals,
                sold_animals,
                group_stillborn_newborn_calves,
                group_newborn_calves,
                group_sold_newborn_calves,
            ) = self._perform_daily_routines_for_animals(time, animals)
            if animal_group_name == "calves":
                weaned_calves = [calf for calf in group_graduated_animals if calf.animal_type == AnimalType.HEIFER_I]

                self.herd_statistics.average_age_at_weaning = (
                    sum(calf.days_born for calf in weaned_calves) / len(weaned_calves) if weaned_calves else None
                )
            if animal_group_name == "heiferIs":
                graduated_heifers = [
                    heifer for heifer in group_graduated_animals if heifer.animal_type == AnimalType.HEIFER_II
                ]

                self.herd_statistics.average_age_at_heiferII_graduation = (
                    sum(heifer.days_born for heifer in graduated_heifers) / len(graduated_heifers)
                    if graduated_heifers
                    else None
                )
            collect_birth_results = animal_group_name in ["heiferIIIs", "cows"]
            if collect_birth_results:
                daily_herd_updates.stillborn_newborn_calves += group_stillborn_newborn_calves
                daily_herd_updates.newborn_calves += group_newborn_calves
                daily_herd_updates.sold_newborn_calves += group_sold_newborn_calves
            if animal_group_name == "heiferIIs":
                graduated_heifers = [
                    heifer for heifer in group_graduated_animals if heifer.animal_type == AnimalType.HEIFER_III
                ]

                self.herd_statistics.average_age_at_heiferIII_graduation = (
                    sum(heifer.days_born for heifer in graduated_heifers) / len(graduated_heifers)
                    if graduated_heifers
                    else None
                )
                daily_herd_updates.sold_heiferIIs = sold_animals
            elif animal_group_name == "heiferIIIs":
                self.herd_statistics.heiferIII_to_cow_transitions += sum(
                    animal.animal_type == AnimalType.LAC_COW for animal in group_graduated_animals
                )
                sold_cows, dead_cows = self._process_daily_removals(group_graduated_animals, time)
                sold_animals.extend(sold_cows)
                sold_animals.extend(dead_cows)
                daily_herd_updates.sold_and_died_cows.extend(sold_cows)
                daily_herd_updates.sold_and_died_cows.extend(dead_cows)
            elif animal_group_name == "cows":
                self.herd_statistics.multiparous_calvings += sum(
                    animal.events.get_most_recent_date(animal_constants.NEW_BIRTH) == animal.days_born
                    and animal.reproduction.calves >= 2
                    for animal in animals
                )
                sold_cows, dead_cows = self._process_daily_removals(animals, time)
                sold_animals.extend(sold_cows)
                sold_animals.extend(dead_cows)
                daily_herd_updates.sold_and_died_cows.extend(sold_animals)

            daily_herd_updates.graduated_animals += group_graduated_animals
            daily_herd_updates.removed_animals += sold_animals
        return daily_herd_updates

    def _apply_daily_herd_structure_updates(
        self,
        graduated_animals: list[Animal],
        newborn_calves: list[Animal],
        removed_animals: list[Animal],
        available_feeds: list[Feed],
        time: RufasTime,
        weather: Weather,
    ) -> None:
        """Apply animal additions, removals, and herd-size adjustments after daily routines run."""
        newly_added_animals: list[Animal] = []
        adjust_herd_size: bool = time.simulation_day > 0 and time.simulation_day % self.adjustment_period == 0
        if adjust_herd_size:
            herd_resize_sold_cows = self._check_if_cows_need_to_be_sold(
                simulation_day=time.simulation_day, removed_animal=removed_animals
            )
            self._update_sold_and_died_cow_statistics(herd_resize_sold_cows)
            removed_animals += herd_resize_sold_cows
            newly_added_animals = self._check_if_replacement_heifers_needed(time=time)
            if newly_added_animals:
                pregnant_newly_added_animals = [animal for animal in newly_added_animals if animal.is_pregnant]
                self._initialize_pregnancy_for_pregnant_animals_entering_the_herd(pregnant_newly_added_animals, time)

        self._update_herd_structure(
            graduated_animals=graduated_animals,
            newborn_calves=newborn_calves,
            newly_added_animals=newly_added_animals,
            removed_animals=removed_animals,
            available_feeds=available_feeds,
            current_day_conditions=weather.get_current_day_conditions(time),
            simulation_day=time.simulation_day,
        )

    def _collect_manure_outputs_by_pen(
        self,
    ) -> tuple[dict[str, ManureStream], dict[str, AnimalManureExcretions], dict[str, float]]:
        """Collect manure streams, manure excretions, and enteric methane emissions from all pens."""
        enteric_methane_emission_by_pen: dict[str, float] = {}
        animal_manure_excretions_by_pen: dict[str, AnimalManureExcretions] = {}
        herd_manager_output: dict[str, ManureStream] = {}
        for pen in self.all_pens:
            pen_key = f"{pen.animal_combination.name}_PEN_{pen.id}"
            animal_manure_excretions_by_pen[pen_key] = pen.total_manure_excretion
            herd_manager_output.update(pen.get_manure_streams())
            enteric_methane_emission_by_pen[pen_key] = pen.total_enteric_methane

        return herd_manager_output, animal_manure_excretions_by_pen, enteric_methane_emission_by_pen

    def _calculate_heifer_average_daily_weight_gain(self, simulation_day: int) -> None:
        """
        Calculates average daily weight gain for heifers across all pens and
        animal types.

        Parameters
        ----------
        simulation_day : int
            Current simulation day, used to backfill missing entries for newly
            tracked pens.

        Notes
        -----
        Only pens with ``AnimalCombination.GROWING`` or
        ``AnimalCombination.GROWING_AND_CLOSE_UP`` are evaluated; all other pen
        types are skipped. Note that the ``AnimalCombination.CLOSE_UP`` pens
        which contains heiferIIIs and dry cows are not evaluated.

        For each eligible pen, the average is computed over all animals whose
        ``animal_type.is_heifer`` is ``True``. If no heifers are present, the
        pen's value is set to ``None``. If heifers are present and the pen is
        seen for the first time, all prior simulation days are backfilled with
        ``None``. The backfill uses ``AnimalModuleReporter.report_herd_statistics_data``
        as the class and function in the ``info_map`` so that backfilled entries
        share the same variable name as values recorded during normal reporting.


        Per-animal-type averages are also computed independently across the full
        herd for Heifer I, II, and III groups. Groups with no animals are set
        to ``None``.
        """
        for pen in self.all_pens:
            if pen.animal_combination in [AnimalCombination.GROWING, AnimalCombination.GROWING_AND_CLOSE_UP]:
                average_daily_weight_gain: float | None = None
                heifers_in_pen = [heifer for heifer in pen.animals_in_pen.values() if heifer.animal_type.is_heifer]
                if len(heifers_in_pen) > 0:
                    average_daily_weight_gain = sum([heifer.growth.daily_growth for heifer in heifers_in_pen]) / len(
                        heifers_in_pen
                    )
                    if str(pen.id) not in self.herd_statistics.heifer_average_daily_gain_by_pen:
                        om = OutputManager()
                        info_map = {
                            "class": AnimalModuleReporter.__name__,
                            "function": AnimalModuleReporter.report_herd_statistics_data.__name__,
                            "units": MeasurementUnits.KILOGRAMS_PER_DAY,
                        }
                        om.add_variable_bulk(
                            [
                                ({"name": "", "value": None}, dict(info_map, **{"simulation_day": sim_day}))
                                for sim_day in range(0, simulation_day)
                            ]
                        )
                self.herd_statistics.heifer_average_daily_gain_by_pen[str(pen.id)] = average_daily_weight_gain

        heifers_by_animal_type = {
            AnimalType.HEIFER_I: self.heiferIs,
            AnimalType.HEIFER_II: self.heiferIIs,
            AnimalType.HEIFER_III: self.heiferIIIs,
        }
        for animal_type, heifers in heifers_by_animal_type.items():
            self.herd_statistics.heifer_average_daily_gain_by_animal_type[animal_type] = (
                sum([heifer.growth.daily_growth for heifer in heifers]) / len(heifers) if len(heifers) > 0 else None
            )

    def _warn_when_lactating_cows_have_no_milk(self, time: RufasTime) -> None:
        """Warn when lactating cows have no milk production after the first day in milk."""
        no_milk_cow_num = len(
            [
                cow
                for cow in self.cows
                if cow.milk_production.daily_milk_produced == 0 and cow.is_milking and cow.days_in_milk > 1
            ]
        )
        all_milking_cow_num = len([cow for cow in self.cows if cow.is_milking and cow.days_in_milk > 1])
        if no_milk_cow_num > 0:
            self.om.add_warning(
                "Warning: lactating cows with no production",
                f"There are {no_milk_cow_num}/{all_milking_cow_num} lactating cows with no milking production "
                f"on simulation day {time.simulation_day}.",
                info_map={
                    "class": self.__class__.__name__,
                    "function": self.execute_daily_routines.__name__,
                    "simulation_day": time.simulation_day,
                },
            )

    def _report_daily_routine_outputs(
        self,
        herd_manager_output: dict[str, ManureStream],
        animal_manure_excretions_by_pen: dict[str, AnimalManureExcretions],
        enteric_methane_emission_by_pen: dict[str, float],
        simulation_day: int,
    ) -> None:
        """Report the daily outputs generated by herd manager routines."""
        AnimalModuleReporter.report_enteric_methane_emission(enteric_methane_emission_by_pen)
        AnimalModuleReporter.report_daily_animal_population(self.herd_statistics, simulation_day)
        AnimalModuleReporter.report_herd_statistics_data(self.herd_statistics, simulation_day)
        AnimalModuleReporter.report_daily_reproduction_statistics(
            self.daily_herd_reproduction_statistics, simulation_day
        )
        AnimalModuleReporter.report_manure_excretions(animal_manure_excretions_by_pen, simulation_day)
        AnimalModuleReporter.report_manure_streams(herd_manager_output, simulation_day)
        AnimalModuleReporter.report_milk(self.daily_milk_report, simulation_day)
        AnimalModuleReporter.report_305_day_milk_yield(
            self._average_305_day_milk_yield_for_cows(self.cows),
            self.average_l1_305_day_milk_yield,
            self.average_l2_305_day_milk_yield,
            self.average_l3_plus_305_day_milk_yield,
        )
        self._report_ration(simulation_day)
        self._calculate_and_report_average_genetics(simulation_day)

    def execute_daily_routines(
        self,
        available_feeds: list[Feed],
        time: RufasTime,
        weather: Weather,
    ) -> dict[str, ManureStream]:
        """
        Perform daily routines for managing animal herds and updating associated data.

        Parameters
        ----------
        available_feeds : list[Feed]
            A list of feed resources available for the day.
        time : RufasTime
            An instance of the RufasTime object representing the current time and simulation day.
        weather : Weather
            An object providing weather conditions affecting herd activities.

        Returns
        -------
        dict[str, ManureStream]
            A list of dictionaries containing manure data for each pen in the herd.

        Notes
        -----
        This method handles all daily activities related to the management of animal herds,
        including animal transitions (graduation, removal), sales, births, updates to herd
        statistics, and manure data collection.

        Daily Herd Routine Process:
        1. Reset the daily herd statistics (the cumulative herd reproduction statistics persist
           across the whole simulation and are not reset here).
        2. Run per-animal daily routines for calves, heifer groups, and cows.
        3. Collect herd-level updates from those routines, including graduations, removals, births, and sales.
        4. Update sold-animal and stillborn-calf statistics.
        5. Apply herd structure changes, including removals, additions, pen moves, and periodic replacement logic.
        6. Record pen history and collect manure and enteric methane outputs by pen.
        7. Recompute herd statistics and warn about lactating cows with no milk production.
        8. Report daily herd outputs, including population, herd statistics, manure, milk, ration, and genetics.

        """
        self._reset_daily_statistics()
        self.daily_herd_reproduction_statistics = HerdReproductionStatistics()

        # Release today's female-calf keep tags (count-based retention) before births occur,
        # so calves born today can fulfill them.
        self.calf_retention_policy.begin_day(time)

        daily_herd_updates = self._process_daily_herd_updates(time)
        self.herd_statistics.calves_entering_farm_system = sum(
            calf.sex == Sex.FEMALE and calf.bred_from_semen != SemenType.BEEF
            for calf in daily_herd_updates.newborn_calves
        )
        self.herd_statistics.born_calf_num = len(
            daily_herd_updates.stillborn_newborn_calves
            + daily_herd_updates.sold_newborn_calves
            + daily_herd_updates.newborn_calves
        )

        self._update_sold_animal_statistics(
            sold_newborn_calves=daily_herd_updates.sold_newborn_calves,
            sold_heiferIIs=daily_herd_updates.sold_heiferIIs,
            sold_and_died_cows=daily_herd_updates.sold_and_died_cows,
        )

        self._update_stillborn_calf_statistics(daily_herd_updates.stillborn_newborn_calves)
        self._apply_daily_herd_structure_updates(
            daily_herd_updates.graduated_animals,
            daily_herd_updates.newborn_calves,
            daily_herd_updates.removed_animals,
            available_feeds,
            time,
            weather,
        )

        self.daily_herd_reproduction_statistics.num_do_not_breed_cows = sum(
            cow.reproduction.do_not_breed for cow in self.cows
        )

        # On the last day of the simulation year, warn if too few female calves were born to
        # meet the count-based keep target (no-op under rate-based retention).
        self.calf_retention_policy.finalize_day(time)

        self.record_pen_history(time.simulation_day)
        (
            herd_manager_output,
            animal_manure_excretions_by_pen,
            enteric_methane_emission_by_pen,
        ) = self._collect_manure_outputs_by_pen()

        self.update_herd_statistics(time.simulation_day)
        self._warn_when_lactating_cows_have_no_milk(time)

        self._report_daily_routine_outputs(
            herd_manager_output,
            animal_manure_excretions_by_pen,
            enteric_methane_emission_by_pen,
            time.simulation_day,
        )

        return herd_manager_output

    def _calculate_and_report_average_genetics(self, simulation_day: int) -> None:
        """
        Calculates and reports the average genetics for the herd, calves, heiferIs, heiferIIs, heiferIIIs, and cows.
        """
        if not AnimalConfig.simulate_genetics:
            return
        animal_groups = [
            ("herd", self.all_animals),
            ("calves", self.calves),
            ("heiferI", self.heiferIs),
            ("heiferII", self.heiferIIs),
            ("heiferIII", self.heiferIIIs),
            ("cow", self.cows),
        ]
        for animal_group_name, animal_group in animal_groups:
            genetics_values = [animal.genetics for animal in animal_group if animal.genetics is not None]
            average_genetics = Genetics.calculate_average_genetic_values(genetics_values)
            AnimalModuleReporter.report_average_genetics(average_genetics, animal_group_name, simulation_day)

    def _report_ration(self, simulation_day: int) -> None:
        """Report the ration for all pens."""
        herd_total_ration: dict[str, float] = {}
        for pen in self.all_pens:
            AnimalModuleReporter.report_daily_pen_total(
                str(pen.id), pen.animal_combination.name, len(pen.animals_in_pen), simulation_day
            )

            current_pen_ration = pen.total_pen_ration
            AnimalModuleReporter.report_daily_ration_per_pen(
                str(pen.id), pen.animal_combination.name, current_pen_ration, simulation_day
            )
            for key, amount in current_pen_ration.items():
                if key not in herd_total_ration.keys():
                    herd_total_ration[key] = 0.0
                herd_total_ration[key] += amount

        AnimalModuleReporter.report_daily_herd_total_ration(herd_total_ration, simulation_day)

    def _create_newborn_calf(self, newborn_calf_config: NewBornCalfValuesTypedDict, time: RufasTime) -> Animal:
        """
        Creates a new newborn calf instance and records its entry event in the herd if it is not sold.

        Parameters
        ----------
        newborn_calf_config : NewBornCalfValuesTypedDict
            Configuration for the newborn calf containing its attributes.
        time : RufasTime
            The current time in the simulation.

        Returns
        -------
        Animal
            An instance of the Animal class representing the newly created newborn calf.

        """
        newborn_calf_config["id"] = AnimalPopulation.next_id()
        newborn_calf: Animal = Animal(args=newborn_calf_config, time=time)
        self.calf_retention_policy.apply_retention_decision(newborn_calf, time.simulation_day)
        if newborn_calf.sold or newborn_calf.stillborn:
            return newborn_calf
        if AnimalConfig.simulate_genetics and newborn_calf.genetics is not None:
            mean_tbv_fat, mean_tbv_protein = Genetics.calculate_average_tbv(
                [animal.genetics for animal in self.calves if animal.genetics is not None]
            )
            newborn_calf.genetics.calculate_ebv_and_ranking_index(
                newborn_calf.animal_type, mean_tbv_fat, mean_tbv_protein, newborn_calf.calves
            )
        newborn_calf.events.add_event(newborn_calf.days_born, time.simulation_day, animal_constants.ENTER_HERD)
        return newborn_calf

    def _cull_ranking_value(self, cow: Animal) -> float:
        """
        Returns the value used to rank ``cow`` for a low production cull, based on the user-defined
        ``cull_ranking_criteria``.

        Parameters
        ----------
        cow : Animal
            The cow to compute a ranking value for.

        Returns
        -------
        float
            The cow's daily milk production when ``cull_ranking_criteria`` is ``"milk"``, or its
            305-day milk yield when it is ``"305_day_milk"``.

        Raises
        ------
        ValueError
            If ``cull_ranking_criteria`` is not one of the supported options.

        """
        if self.cull_ranking_criteria == animal_constants.CULL_RANKING_CRITERIA_MILK:
            return cow.milk_production.daily_milk_produced
        if self.cull_ranking_criteria == animal_constants.CULL_RANKING_CRITERIA_305_DAY_MILK:
            return cow.milk_production.milk_305_day_yield
        raise ValueError(
            f"Invalid cull_ranking_criteria '{self.cull_ranking_criteria}'. "
            f"Valid options are {animal_constants.CULL_RANKING_CRITERIA_OPTIONS}."
        )

    def _get_cow_removal_index(self, removed_animal: list[Animal]) -> int | None:
        """
        Finds the index of the lowest-ranked cow that is eligible for a low production cull.

        Eligibility is governed by the ``cull_eligibility_minimum_days_in_milk`` and
        ``cull_eligibility_maximum_days_carried_calf`` user inputs (protecting fresh and
        late-pregnant cows respectively), and ranking is governed by the ``cull_ranking_criteria``
        user input. The lowest-ranked eligible cow is selected for removal.

        Returns
        -------
        int | None
            Index into ``self.cows`` of the lowest-ranked eligible cow, or ``None`` if no
            eligible cow exists.
        """
        eligible_indices = []

        for index, cow in enumerate(self.cows):
            if cow in removed_animal:
                continue
            eligible_for_removal = (
                cow.days_in_milk > self.cull_eligibility_minimum_days_in_milk
                and cow.days_in_pregnancy < self.cull_eligibility_maximum_days_carried_calf
            )
            if eligible_for_removal:
                eligible_indices.append(index)

        if not eligible_indices:
            return None

        return min(eligible_indices, key=lambda i: self._cull_ranking_value(self.cows[i]))

    def _check_if_cows_need_to_be_sold(self, simulation_day: int, removed_animal: list[Animal]) -> list[Animal]:
        """Checks if surplus cows need to be sold based on herd size."""
        animals_removed: list[Animal] = []

        while len(self.cows) > self.selling_threshold and len(self.cows) > 0:
            remove_index = self._get_cow_removal_index(removed_animal)

            if remove_index is None:
                info_map = {
                    "class": self.__class__.__name__,
                    "function": self._check_if_cows_need_to_be_sold.__name__,
                    "simulation_day": simulation_day,
                }
                self.om.add_error(
                    "Unable to adjust herd size", "There are no cow that's qualified to be sold.", info_map
                )
                break

            removed_cow = self.cows.pop(remove_index)
            removed_cow.sold_at_day = simulation_day
            removed_cow.cull_reason = animal_constants.LOW_PRODUCTION_CULL
            animals_removed.append(removed_cow)

        return animals_removed

    def _check_if_replacement_heifers_needed(self, time: RufasTime) -> list[Animal]:
        """
        Checks if replacement heifers are needed to maintain the herd size.

        Parameters
        ----------
        time : RufasTime
            An instance of the RufasTime class providing the current simulation day and date.

        Returns
        -------
        list[Animal]
            A list of heiferIIIs bought.

        Notes
        -----
        This function determines whether additional heiferIIIs need to be added to the herd based on
        the current herd size, purchase thresholds, and the availability of heifers in the
        replacement market.

        """
        animals_added: list[Animal] = []
        while (
            len(self.cows) + self.herd_statistics.bought_heifer_num < self.buying_threshold and time.simulation_day > 1
        ):
            if len(self.replacement_market) == 0:
                break
            replacement = self.replacement_market.pop(0)
            replacement.events.add_event(replacement.days_born, time.simulation_day, animal_constants.ENTER_HERD)
            replacement.nutrients.total_phosphorus_in_animal = (
                0.0072 * replacement.body_weight * GeneralConstants.KG_TO_GRAMS
            )
            if AnimalConfig.simulate_genetics:
                self._update_replacement_animal_genetics(replacement, time)
            animals_added.append(replacement)
            self.herd_statistics.bought_heifer_num += 1

        return animals_added

    def _update_replacement_animal_genetics(self, replacement: Animal, time: RufasTime) -> None:
        """
        Updates the genetic values of a replacement animal.

        Parameters
        ----------
        replacement : Animal
            The purchased replacement animal whose genetic values are to be updated.
        time : RufasTime
            RufasTime object containing the current date of the simulation, used to derive the replacement's
            birth year.

        Notes
        -----
        A purchased replacement comes from the national population rather than from this herd, so both its true
        breeding values and its estimated breeding values are centered on the national average breeding values of
        its birth year.

        """
        replacement_birth_date = time.current_date.date() - timedelta(days=replacement.days_born)
        replacement.genetics = Genetics(birth_year=replacement_birth_date.year, animal_type=replacement.animal_type)
        national_average_fat, national_average_protein = Genetics.get_national_average_breeding_values(
            replacement_birth_date.year
        )
        replacement.genetics.calculate_ebv_and_ranking_index(
            replacement.animal_type, national_average_fat, national_average_protein, replacement.calves
        )

    def _remove_animal_from_current_array(self, animal: Animal) -> None:
        """
        Remove an animal object from the current array that it belongs to.

        Parameters
        ----------
        animal : Animal
            The animal instance to be removed from its current array.

        """
        self.calves = [calf for calf in self.calves if calf != animal]
        self.heiferIs = [heiferI for heiferI in self.heiferIs if heiferI != animal]
        self.heiferIIs = [heiferII for heiferII in self.heiferIIs if heiferII != animal]
        self.heiferIIIs = [heiferIII for heiferIII in self.heiferIIIs if heiferIII != animal]
        self.cows = [cow for cow in self.cows if cow != animal]

    def _add_animal_to_new_array(self, animal: Animal) -> None:
        """
        Adds an animal to the appropriate array based on its type.

        Parameters
        ----------
        animal : Animal
            The animal object to be added to the respective array based on its `animal_type`.

        """
        animal_type_to_array_map: dict[AnimalType, list[Animal]] = {
            AnimalType.CALF: self.calves,
            AnimalType.HEIFER_I: self.heiferIs,
            AnimalType.HEIFER_II: self.heiferIIs,
            AnimalType.HEIFER_III: self.heiferIIIs,
            AnimalType.LAC_COW: self.cows,
            AnimalType.DRY_COW: self.cows,
        }
        new_array = animal_type_to_array_map[animal.animal_type]
        new_array.append(animal)

    def _update_animal_array(self, animal: Animal) -> None:
        """
        Updates the internal animal array by removing the given animal from its current
        array and adding it to a new array.

        Parameters
        ----------
        animal : Animal
            The animal object to update in the internal arrays.

        """
        self._remove_animal_from_current_array(animal)
        self._add_animal_to_new_array(animal)

    def _handle_graduated_animals(
        self,
        graduated_animals: list[Animal],
        available_feeds: list[Feed],
        current_day_conditions: CurrentDayConditions,
        simulation_day: int,
    ) -> None:
        """
        Reassigns animals that have graduated to a new pen, and updates the pen id map.

        Parameters
        ----------
        graduated_animals : list[Animal]
            List of animals that have graduated and need to be reassigned to a new pen.
        available_feeds : list[Feed]
            Nutrition information of feeds available to formulate animals rations with.
        current_day_conditions : CurrentDayConditions
            Object representing the current conditions of the day.
        simulation_day : int
            Day of simulation.

        """
        for animal in graduated_animals:
            self._remove_animal_from_pen_and_id_map(animal)
            self._update_animal_array(animal)
            self._add_animal_to_pen_and_id_map(animal, available_feeds, current_day_conditions, simulation_day)

    def _handle_newly_added_animals(
        self,
        new_animals: list[Animal],
        available_feeds: list[Feed],
        current_day_conditions: CurrentDayConditions,
        simulation_day: int,
    ) -> None:
        """
        Adds newly added animals to their appropriate pen and updates the pen id map.

        Parameters
        ----------
        new_animals : list[Animal]
            List of newly added animals.
        available_feeds : list[Feed]
            Nutrition information of feeds available to formulate animals rations with.
        current_day_conditions : CurrentDayConditions
            Object representing the current conditions of the day.
        simulation_day: int
            Day of simulation.

        """
        for animal in new_animals:
            self._add_animal_to_pen_and_id_map(animal, available_feeds, current_day_conditions, simulation_day)
            self._add_animal_to_new_array(animal)

    def _remove_animal_from_pen_and_id_map(self, animal: Animal) -> None:
        """
        Removes animal from its current pen, and removes it from the pen id map.

        Parameters
        ----------
        animal : Animal
            The animal to be removed from its current pen and the pen id map.

        """
        pen_id = self.animal_to_pen_id_map[animal.id]
        self.all_pens[pen_id].remove_animals_by_ids([animal.id])
        del self.animal_to_pen_id_map[animal.id]
        self._remove_animal_from_current_array(animal)

    def _add_animal_to_pen_and_id_map(
        self,
        animal: Animal,
        available_feeds: list[Feed],
        current_day_conditions: CurrentDayConditions,
        simulation_day: int,
    ) -> None:
        """
        Adds animal to pen with the lowest stocking density, and updates the pen id map accordingly.

        Parameters
        ----------
        animal : Animal
            The animal to be added to a pen.
        available_feeds : list[Feed]
            Nutrition information of feeds available to formulate animals rations with.
        current_day_conditions : CurrentDayConditions
            Object representing the current conditions of the day.
        simulation_day : int
            Day of simulation.

        """
        animal_combination = self.ANIMAL_GROUPING_SCENARIO.find_animal_combination(animal)
        pen_with_min_stocking_density = min(
            self.pens_by_animal_combination[animal_combination],
            key=lambda p: p.current_stocking_density,
        )
        if pen_with_min_stocking_density.is_populated:
            pen_with_min_stocking_density.update_animals([animal], animal_combination, available_feeds)
        else:
            pen_with_min_stocking_density.insert_single_animal_into_animals_in_pen_map(animal)
            pen_with_min_stocking_density.set_animal_nutritional_requirements(
                temperature=current_day_conditions.mean_air_temperature, available_feeds=available_feeds
            )

            if self.is_ration_defined_by_user:
                user_defined_ration_feed_ids = RationManager.get_user_defined_ration_feeds(
                    pen_with_min_stocking_density.animal_combination
                )
                pen_available_feeds = self._find_pen_available_feeds(available_feeds, user_defined_ration_feed_ids)
            else:
                pen_available_feeds = self._find_pen_available_feeds(available_feeds, RationManager.ration_feeds)
            self._reformulate_ration_single_pen(
                pen=pen_with_min_stocking_density,
                pen_available_feeds=pen_available_feeds,
                current_temperature=current_day_conditions.mean_air_temperature,
                simulation_day=simulation_day,
            )

        self.animal_to_pen_id_map[animal.id] = pen_with_min_stocking_density.id

    def initialize_pens(self, all_pen_data: list[dict[str, Any]]) -> None:
        """
        Populates the list of pens with the information from the input json file.

        Parameters
        ----------
        all_pen_data: list[dict[str, Any]]
            List containing information about the pens.

        """
        for pen_data in all_pen_data:
            animal_combination_value: str = pen_data.get("animal_combination", "")
            pen_id = pen_data.get("id", 0)
            pen_name = pen_data.get("name", "")
            animal_combination = AnimalCombination(AnimalCombination[animal_combination_value].value)
            vertical_dist_to_milking_parlor = pen_data.get("vertical_dist_to_milking_parlor", 0.0)
            horizontal_dist_to_milking_parlor = pen_data.get("horizontal_dist_to_milking_parlor", 0.0)
            number_of_stalls = pen_data.get("number_of_stalls", 0)
            housing_type = pen_data.get("housing_type", "")
            pen_type = pen_data.get("pen_type", "")
            max_stocking_density = pen_data.get("max_stocking_density", 0.0)
            minutes_away_for_milking = pen_data.get("minutes_away_for_milking", 120)
            first_parlor_processor = pen_data.get("first_parlor_processor", None)
            parlor_stream_name = pen_data.get("parlor_stream_name", None)
            manure_streams = pen_data.get("manure_streams")

            pen = Pen(
                pen_id=pen_id,
                pen_name=pen_name,
                vertical_dist_to_milking_parlor=vertical_dist_to_milking_parlor,
                horizontal_dist_to_milking_parlor=horizontal_dist_to_milking_parlor,
                number_of_stalls=number_of_stalls,
                housing_type=housing_type,
                pen_type=pen_type,
                max_stocking_density=max_stocking_density,
                animal_combination=animal_combination,
                minutes_away_for_milking=minutes_away_for_milking,
                first_parlor_processor=first_parlor_processor,
                parlor_stream_name=parlor_stream_name,
                manure_streams=manure_streams,
            )

            self.all_pens.append(pen)

    def allocate_animals_to_pens(self, simulation_day: int) -> None:
        """
        Allocate animals to pens based on the current animal population and the number of pens available.
        This method distributes the animals among the pens, ensuring that the animal density of each pen matches
        the overall density as closely as possible.
        """

        self._sort_cows_before_allocation()

        for animal_combination, animals in self.animals_by_combination.items():
            self._allocate_animals_to_pens_helper(
                animals,
                self.pens_by_animal_combination[animal_combination],
            )

        self.fully_update_animal_to_pen_id_map(simulation_day)

    def _plan_animal_allocation(
        self,
        num_animals: int,
        max_spaces_in_pens: list[int],
    ) -> list[int]:
        """
        Make an allocation plan to distribute animals across pens based on overall pen density,
        allowing controlled overstocking if the number of animals exceeds total pen capacity.

        Parameters
        ----------
        num_animals : int
            The total number of animals to allocate. Must be a non-negative integer.
        max_spaces_in_pens : list[int]
            A list of integers representing the maximum number of animals each pen can accommodate
            without overstocking. Each integer must be positive.

        Returns
        -------
        list[int]
            A list of integers representing the number of animals allocated to each pen.
            Each value may exceed the pen's capacity if overstocking occurs.

        Raises
        ------
        RuntimeError
            If the total number of allocated animals does not match the number of animals provided.

        Notes
        -----
        General rules:
        1. Animals are allocated proportionally across pens based on overall density,
        ensuring even distribution relative to pen capacity.
        2. Each pen receives animals up to a calculated allocation limit:
        `ceil(overall_density * pen_capacity)`.
        3. If the total number of animals exceeds the sum of all pen capacities,
        the excess animals are distributed proportionally, allowing pens to exceed capacity.
        4. Warnings are logged for any pen that becomes overstocked.
        5. All animals are guaranteed to be allocated.

        This allocation strategy prioritizes proportional and fair distribution by calculating
        an overall density and applying it to each pen's capacity. The result ensures that
        pen densities remain consistent even under overstocking scenarios.

        Pens are sorted by allocation limit, and animals are allocated in that order. The final
        pen receives any remaining animals to guarantee full allocation.

        Overstocking is permitted when necessary and is handled fairly based on capacity-derived
        allocation limits. Logging ensures that overstocked pens are tracked for review.

        Examples
        --------
        >>> _plan_animal_allocation(num_animals=90, max_spaces_in_pens=[30, 30, 30], simulation_day=1)
        [30, 30, 30]

        >>> _plan_animal_allocation(num_animals=95, max_spaces_in_pens=[30, 30, 30], simulation_day=1)
        [32, 32, 31]

        >>> _plan_animal_allocation(num_animals=47, max_spaces_in_pens=[20, 15, 10], simulation_day=1)
        [20, 16, 11]  # Overstocked due to animal count exceeding total capacity

        >>> _plan_animal_allocation(num_animals=70, max_spaces_in_pens=[50, 30, 20], simulation_day=1)
        [35, 21, 14]

        """

        num_pens_for_combination = len(max_spaces_in_pens)
        total_capacity = sum(max_spaces_in_pens)
        allocation = [0] * num_pens_for_combination

        overall_density = num_animals / total_capacity
        allocation_limits = [math.ceil(overall_density * capacity) for capacity in max_spaces_in_pens]

        sorted_pen_indices = sorted(range(num_pens_for_combination), key=lambda i: (allocation_limits[i], i))

        remaining_animals = num_animals
        for pen_index in sorted_pen_indices[:-1]:
            allocation[pen_index] = min(allocation_limits[pen_index], remaining_animals)
            remaining_animals -= allocation[pen_index]

        last_pen = sorted_pen_indices[-1]
        allocation[last_pen] = remaining_animals

        if sum(allocation) != num_animals:
            error_message = (
                f"Sanity check failed: allocated {sum(allocation)} animals across {num_pens_for_combination} pens, "
                f"expected {num_animals}. This is a problem in the pen allocation itself. Please report it to the "
                "RuFaS developers."
            )
            self.om.add_error(
                "Plan pen-allocation error",
                error_message,
                info_map={"class": self.__class__.__name__, "function": self._plan_animal_allocation.__name__},
            )
            raise RuntimeError(error_message)

        return allocation

    def _execute_allocation_plan(
        self,
        allocation_plan: list[int],
        animals: list[Animal],
        animal_pens: list[Pen],
    ) -> None:
        """
        Execute an allocation plan to distribute animals into pens according to the given plan.

        Parameters
        ----------
        allocation_plan : list[int]
            A list of integers representing the number of animals to be allocated to each pen.
            The length of the allocation_plan list must match the number of pens in animal_pens.
        animals : list[Animal]
            A list of animals to be allocated among the pens.
        animal_pens : list[Pen]
            A list of Pen objects representing the pens to which animals will be allocated.

        Raises
        ------
        ValueError
            If the length of the allocation plan does not match the number of pens.
            If the sum of the allocation plan does not match the number of animals.

        Notes
        -----
        This method iterates over the provided allocation plan and updates each pen with the specified number
        of animals.

        """
        if len(allocation_plan) != len(animal_pens):
            self.om.add_error(
                "Execute pen-allocation error",
                "The length of the allocation plan must match the number of pens. "
                f"Got allocation_plan of length {len(allocation_plan)} with "
                f"total of {len(animals)} animals",
                info_map={"class": self.__class__.__name__, "function": self._execute_allocation_plan.__name__},
            )
            raise ValueError("The length of the allocation plan must match the number of pens.")
        elif sum(allocation_plan) != len(animals):
            self.om.add_error(
                "Execute pen-allocation error",
                "The sum of the allocation plan must match the number of animals. "
                f"Got allocation_plan sum of {sum(allocation_plan)} with "
                f"animal_pens number of {len(animal_pens)}",
                info_map={"class": self.__class__.__name__, "function": self._execute_allocation_plan.__name__},
            )
            raise ValueError("The sum of the allocation plan must match the number of animals.")

        start_animal_count = 0
        for index, count in enumerate(allocation_plan):
            end = start_animal_count + count
            animal_pens[index].insert_animals_into_animals_in_pen_map(animals[start_animal_count:end])
            start_animal_count = end

    def _sort_cows_before_allocation(self) -> None:
        """Sort cows by days_in_milk in increasing order."""
        self.cows = list(filter(lambda cow: not cow.is_milking, self.cows)) + sorted(
            list(filter(lambda cow: cow.is_milking, self.cows)), key=lambda cow: cow.days_in_milk
        )

    def _calculate_max_animal_spaces_per_pen(self, num_stalls: int, max_stocking_density: float) -> int:
        """
        Calculate the maximum number of animal spaces available per pen based on the user density.

        Parameters
        ----------
        num_stalls : int
            The number of stalls in the pen. Must be greater than or equal to 0.
        max_stocking_density : float
            The maximum stocking density for the pen. Must be greater than or equal to 0.

        Returns
        -------
        int
            The maximum number of animal spaces available in the pen.

        Raises
        ------
        ValueError
            If the number of stalls or maximum stocking density is less than 0.

        Examples
        --------
        >>> HerdManager._calculate_max_animal_spaces_per_pen(num_stalls=10, max_stocking_density=1.5)
        15
        >>> HerdManager._calculate_max_animal_spaces_per_pen(num_stalls=5, max_stocking_density=2.0)
        10

        """

        if num_stalls < 0 or max_stocking_density < 0:
            self.om.add_error(
                "Calculate max animals spaces per pen error",
                "The number of stalls and maximum stocking density must be greater than or equal to 0."
                f"num_stalls must be > 0 and got {num_stalls} AND "
                f"max_stocking_density must be > 0 and got {max_stocking_density}.",
                info_map={
                    "class": self.__class__.__name__,
                    "function": self._calculate_max_animal_spaces_per_pen.__name__,
                },
            )
            raise ValueError("The number of stalls and maximum stocking density must be greater than or equal to 0.")

        return int(num_stalls * max_stocking_density)

    def _allocate_animals_to_pens_helper(
        self,
        animals: list[Animal],
        pens: list[Pen],
    ) -> None:
        """
        Allocate animals to pens based on overall density while preventing overcrowding.

        Parameters
        ----------
        animals : List[Union[Calf, HeiferI, HeiferII, HeiferIII, Cow]]
            A list of animal to be allocated to pens.
        pens : List[Pen]
            A list of Pen objects representing the available pens. All these pens should have
            the same animal combination.

        Notes
        -----
        This method distributes the animals among the available pens, ensuring that the density
        in each pen matches the overall density as closely as possible.

        """
        allocation_plan = self._plan_animal_allocation(
            num_animals=len(animals),
            max_spaces_in_pens=[
                self._calculate_max_animal_spaces_per_pen(pen.num_stalls, pen.max_stocking_density) for pen in pens
            ],
        )

        self._execute_allocation_plan(allocation_plan=allocation_plan, animals=animals, animal_pens=pens)

    def fully_update_animal_to_pen_id_map(self, simulation_day: int) -> None:
        """
        Updates the entire animal_to_pen_id_map dictionary so that each animal's ID is
        associated with the pen that animal is in.
        """
        for pen in self.all_pens:
            animals_in_pen = pen.animals_in_pen
            if pen.current_stocking_density > pen.max_stocking_density:
                self.om.add_warning(
                    f"Warning: pen {pen.id} is overstocked",
                    f"Pen {pen.id} has {len(pen.animals_in_pen)} animals, exceeding max capacity "
                    f"of {self._calculate_max_animal_spaces_per_pen(pen.num_stalls, pen.max_stocking_density)} "
                    f"on simulation day {simulation_day}.",
                    info_map={
                        "class": self.__class__.__name__,
                        "function": self.fully_update_animal_to_pen_id_map.__name__,
                        "simulation_day": simulation_day,
                    },
                )

            for animal_id in animals_in_pen:
                self.animal_to_pen_id_map[animal_id] = pen.id

    def _gather_pen_history(self, animal_type_list: list[Animal], simulation_day: int) -> None:
        """
        Updates pen history data for a given animal type.

        Checks the current pen ID and pen composition of all animals for a given animal class, and then updates the
        pen history for that type using the update_pen_history() method.

        Parameters
        ----------
        animal_type_list : List[Animal]
            List of animals.
        simulation_day : int
            The current simulation day.

        """
        animal_classes_in_pen_by_pen_id = {pen.id: pen.animal_types_in_pen for pen in self.all_pens}

        for animal in animal_type_list:
            current_pen_id = self.animal_to_pen_id_map[animal.id]
            classes_in_pen = animal_classes_in_pen_by_pen_id[current_pen_id]
            animal.update_pen_history(current_pen_id, simulation_day, classes_in_pen)

    def record_pen_history(self, simulation_day: int) -> None:
        """
        Records the pen history of all the animals.

        Parameters
        ----------
        simulation_day : int
            The current simulation day.

        """
        self._gather_pen_history(self.calves, simulation_day)
        self._gather_pen_history(self.heiferIs, simulation_day)
        self._gather_pen_history(self.heiferIIs, simulation_day)
        self._gather_pen_history(self.heiferIIIs, simulation_day)
        self._gather_pen_history(self.cows, simulation_day)

    def clear_pens(self) -> None:
        """
        Removes animals from pens for re-allocation. This is part of the
        routines that happen every ration interval.
        """

        for pen in self.all_pens:
            pen.clear()

    def end_ration_interval(self, simulation_day: int) -> bool:
        """
        Checks if a new ration should be formulated for the current simulation_day.

        Returns
        -------
        bool
            True if today is the day a new ration has to be formulated,
            False otherwise.

        """
        return simulation_day % self.formulation_interval == 1 or self.formulation_interval == 1 or simulation_day == 0

    def set_milk_type_in_calf_ration_manager(self) -> None:
        """
        Sets the milk type of calves to be either whole or replacement depending on the diet configured by the user.

        """
        if self.is_ration_defined_by_user:
            calf_feeds = list(RationManager.user_defined_rations[AnimalCombination.CALF].keys())
        else:
            calf_feeds = RationManager.ration_feeds[AnimalCombination.CALF]

        if WHOLE_MILK_ID in calf_feeds:
            milk_type = CalfMilkType.WHOLE
        else:
            milk_type = CalfMilkType.REPLACER

        CalfRationManager.set_milk_type(milk_type)

        info_map = {
            "class": self.__class__.__name__,
            "function": self.set_milk_type_in_calf_ration_manager.__name__,
            "milk_type": milk_type.value,
            "calf_feeds": calf_feeds,
        }
        self.om.add_log(
            "Milk type set for calf ration",
            f"Calf requirements routines will assume 100% of calves' milk intake is {milk_type.value}",
            info_map,
        )

    def initialize_nutrient_requirements(self, weather: Weather, time: RufasTime, available_feeds: list[Feed]) -> None:
        """
        Calculates initial nutrient requirements at the beginning of the simulation for initial pen allocation.

        Parameters
        ----------
        weather : Weather
            instance of the Weather class
        time : RufasTime
            instance of the RufasTime class
        available_feeds : list[Feed]
            Nutrition information of feeds available to formulate animals rations with.

        """
        for pen in self.all_pens:
            pen.set_animal_nutritional_requirements(
                weather.get_current_day_conditions(time).mean_air_temperature, available_feeds
            )

    def update_all_max_daily_feeds(
        self, total_inventory: TotalInventory, next_harvest_dates: dict[RUFAS_ID, date], time: RufasTime
    ) -> IdealFeeds:
        """
        Updates the max feeds of all available feeds types based on the current total inventory.

        Parameters
        ----------
        total_inventory : TotalInventory
            The total inventory of all available feeds.
        next_harvest_dates : Dict[RUFAS_ID, date]
            The next harvest date for each applicable feed type.
        time : RufasTime
            RufasTime object.

        Returns
        -------
        IdealFeeds
            The maximum daily feeds for each feed type.

        """
        for rufas_id in next_harvest_dates.keys():
            self._update_single_max_daily_feed(rufas_id, next_harvest_dates[rufas_id], total_inventory, time)

        # TODO: calculate feeds that would ideally be purchased before next harvests based on "herd needs". Issue #2483.
        return IdealFeeds({})

    def _update_single_max_daily_feed(
        self, rufas_id: RUFAS_ID, next_harvest: date, total_inventory: TotalInventory, time: RufasTime
    ) -> None:
        """
        Updates a single max daily feed based on the current amount available, number of animals, and next harvest date.

        Parameters
        ----------
        rufas_id : RUFAS_ID
            The RuFaS Feed ID of the max daily feed to be updated.
        next_harvest : date
            When next harvest of the given RuFaS feed will be.
        total_inventory : TotalInventory
            Total amounts of feeds in inventory.
        time : RufasTime
            RufasTime object.

        """
        total_animal_population = len(self.animal_to_pen_id_map.keys())
        days_until_next_harvest = (next_harvest - time.current_date.date()).days

        self._max_daily_feeds[rufas_id] = (
            total_inventory.available_feeds.get(rufas_id, 0.0) / total_animal_population / days_until_next_harvest
        )

    def _find_pen_available_feeds(
        self, all_available_feeds: list[Feed], user_defined_ration_feed_ids: list[RUFAS_ID]
    ) -> list[Feed]:
        """Find the available feeds for the pen."""
        return [feed for feed in all_available_feeds if feed.rufas_id in user_defined_ration_feed_ids]

    def formulate_rations(
        self,
        available_feeds: list[Feed],
        current_temperature: float,
        ration_interval_length: int,
        simulation_day: int,
    ) -> RequestedFeed:
        """
        Formulates rations for all pens.

        Parameters
        ----------
        available_feeds : List[Feed]
            List of available feeds.
        current_temperature : float
            Current temperature (C).
        ration_interval_length : int
            Length of the ration interval (days).
        simulation_day : int
            Day of simulation.

        Returns
        -------
        RequestedFeed
            Feeds requested to be purchased for the newly formulated rations.

        """
        self.clear_pens()
        self.allocate_animals_to_pens(simulation_day)

        total_requested_feed = RequestedFeed({})
        for pen in self.all_pens:
            if not pen.is_populated:
                pen.ration = {}
                continue
            if self.is_ration_defined_by_user:
                ration_feed_ids = RationManager.get_user_defined_ration_feeds(pen.animal_combination)
            else:
                ration_feed_ids = RationManager.get_ration_feeds(pen.animal_combination)
            pen_available_feeds = self._find_pen_available_feeds(available_feeds, ration_feed_ids)
            self._reformulate_ration_single_pen(pen, pen_available_feeds, current_temperature, simulation_day)
            total_requested_feed += pen.get_requested_feed(ration_interval_length)

        reduced_cows = [cow for cow in self.cows if cow.milk_production.milk_production_reduction > 0]
        if reduced_cows:
            num_reduced = len(reduced_cows)
            avg_reduction = sum(cow.milk_production.milk_production_reduction for cow in reduced_cows) / num_reduced
            self.om.add_warning(
                "Milk production reduced due to ration formulation failure",
                f"{num_reduced} animal(s) had milk production reduced by an average of "
                f"{avg_reduction:.2f} kg to allow ration formulation on simulation day {simulation_day}.",
                info_map={
                    "class": self.__class__.__name__,
                    "function": self.formulate_rations.__name__,
                    "simulation_day": simulation_day,
                    "num_animals_reduced": num_reduced,
                    "avg_reduction_kg": avg_reduction,
                },
            )

        return total_requested_feed

    def _reformulate_ration_single_pen(
        self,
        pen: Pen,
        pen_available_feeds: list[Feed],
        current_temperature: float,
        simulation_day: int,
    ) -> None:
        """
        Reformulates ration for a single pen.

        Parameters
        ----------
        pen : Pen
            Pen that requires ration reformulation.
        pen_available_feeds : List[Feed]
            List of available feeds in this pen.
        current_temperature : float
            Current temperature (C).
        simulation_day : int
            Day of simulation.

        """
        if pen.animal_combination == AnimalCombination.LAC_COW and pen.average_milk_production == 0.0:
            for animal in pen.animals_in_pen:
                pen.animals_in_pen[animal].daily_milking_update_without_history()
        if pen.animal_combination == AnimalCombination.CALF:
            if not self.is_ration_defined_by_user:
                ration_fraction = 100 / len(pen_available_feeds)
                RationManager.user_defined_rations = {}
                RationManager.user_defined_rations[AnimalCombination.CALF] = {
                    feed_id.rufas_id: ration_fraction for feed_id in pen_available_feeds
                }
            pen.use_user_defined_ration(pen_available_feeds, current_temperature)
        else:
            pen.formulate_optimized_ration(
                self.is_ration_defined_by_user,
                pen_available_feeds,
                current_temperature,
                self._max_daily_feeds,
                self.advance_purchase_allowance,
                simulation_day,
            )

    def update_herd_statistics(self, simulation_day: int) -> None:
        """Calculates and updates herd statistics."""
        (
            self.herd_statistics.calf_num,
            self.herd_statistics.heiferI_num,
            self.herd_statistics.heiferII_num,
            self.herd_statistics.heiferIII_num,
            self.herd_statistics.cow_num,
        ) = (len(self.calves), len(self.heiferIs), len(self.heiferIIs), len(self.heiferIIIs), len(self.cows))
        self._calculate_herd_percentages()

        self._update_heifer_reproduction_statistics()

        self._update_cow_reproduction_statistics()
        self._update_cow_milking_statistics()
        self._update_cow_pregnancy_statistics()
        self._update_cow_parity_statistics()
        self._calculate_cow_percentages()

        self._update_average_mature_body_weight()
        self._update_average_cow_body_weight()
        self._update_average_cow_parity()

        self._calculate_heifer_average_daily_weight_gain(simulation_day)

    def _calculate_herd_percentages(self) -> None:
        """Calculates and updates the herd percentages for different animal types."""
        denominator = sum(
            [len(self.calves), len(self.heiferIs), len(self.heiferIIs), len(self.heiferIIIs), len(self.cows)]
        )
        denominator = denominator if denominator > 0 else 1
        pc = Utility.percent_calculator(denominator)
        self.herd_statistics.calf_percent = pc(self.herd_statistics.calf_num)
        self.herd_statistics.heiferI_percent = pc(self.herd_statistics.heiferI_num)
        self.herd_statistics.heiferII_percent = pc(self.herd_statistics.heiferII_num)
        self.herd_statistics.heiferIII_percent = pc(self.herd_statistics.heiferIII_num)
        self.herd_statistics.cow_percent = pc(self.herd_statistics.cow_num)

    def _calculate_cow_percentages(self) -> None:
        """
        Calculates percentages of various cow categories within the herd and updates
        the corresponding attributes of the `herd_statistics` object.
        """
        denominator = self.herd_statistics.cow_num if self.herd_statistics.cow_num > 0 else 1
        pc = Utility.percent_calculator(denominator)
        self.herd_statistics.dry_cow_percent = pc(self.herd_statistics.dry_cow_num)
        self.herd_statistics.milking_cow_percent = pc(self.herd_statistics.milking_cow_num)
        self.herd_statistics.preg_cow_percent = pc(self.herd_statistics.preg_cow_num)
        self.herd_statistics.non_preg_cow_percent = pc(self.herd_statistics.open_cow_num)

    def _calculate_cull_reason_percentages(self) -> None:
        """Calculates the percentage distribution for each culling reason in the herd statistics."""
        denominator = self.herd_statistics.cow_herd_exit_num if self.herd_statistics.cow_herd_exit_num > 0 else 1
        pc = Utility.percent_calculator(denominator)
        for cull_reason in self.herd_statistics.cull_reason_stats:
            self.herd_statistics.cull_reason_stats_percent[cull_reason] = pc(
                self.herd_statistics.cull_reason_stats[cull_reason]
            )

    def _update_cow_parity_statistics(self) -> None:
        """
        Updates statistics related to the parity of cows in the herd.

        Notes
        -----
        Parity-related statistics include:
            - the number of cows for each parity level
            - the average age of cows at different parities
            - the average calving age for each parity
            - the average time between calving and subsequent pregnancy
        This method also calculates the percentage distribution of cows across parity levels relative to the herd
        population. All computed statistics are stored in the `herd_statistics` attribute of the class.

        """
        denominator = self.herd_statistics.cow_num if self.herd_statistics.cow_num > 0 else 1
        parity_1_cows = [cow for cow in self.cows if cow.reproduction.calves == 1]
        parity_2_cows = [cow for cow in self.cows if cow.reproduction.calves == 2]
        parity_3_cows = [cow for cow in self.cows if cow.reproduction.calves == 3]
        parity_4_cows = [cow for cow in self.cows if cow.reproduction.calves == 4]
        parity_5_cows = [cow for cow in self.cows if cow.reproduction.calves == 5]
        parity_greater_than_5_cows = [cow for cow in self.cows if cow.reproduction.calves > 5]
        self.herd_statistics.num_cow_for_parity = {
            "1": len(parity_1_cows),
            "2": len(parity_2_cows),
            "3": len(parity_3_cows),
            "4": len(parity_4_cows),
            "5": len(parity_5_cows),
            "greater_than_5": len(parity_greater_than_5_cows),
        }
        self.herd_statistics.avg_age_for_parity = {
            "1": sum([cow.days_born for cow in parity_1_cows]) / len(parity_1_cows) if len(parity_1_cows) > 0 else 0,
            "2": sum([cow.days_born for cow in parity_2_cows]) / len(parity_2_cows) if len(parity_2_cows) > 0 else 0,
            "3": sum([cow.days_born for cow in parity_3_cows]) / len(parity_3_cows) if len(parity_3_cows) > 0 else 0,
            "4": sum([cow.days_born for cow in parity_4_cows]) / len(parity_4_cows) if len(parity_4_cows) > 0 else 0,
            "5": sum([cow.days_born for cow in parity_5_cows]) / len(parity_5_cows) if len(parity_5_cows) > 0 else 0,
            "greater_than_5": (
                sum([cow.days_born for cow in parity_greater_than_5_cows]) / len(parity_greater_than_5_cows)
                if len(parity_greater_than_5_cows) > 0
                else 0
            ),
        }

        parity_1_calving_age = [cow.events.get_most_recent_date(animal_constants.NEW_BIRTH) for cow in parity_1_cows]
        parity_2_calving_age = [cow.events.get_most_recent_date(animal_constants.NEW_BIRTH) for cow in parity_2_cows]
        parity_3_calving_age = [cow.events.get_most_recent_date(animal_constants.NEW_BIRTH) for cow in parity_3_cows]
        parity_4_calving_age = [cow.events.get_most_recent_date(animal_constants.NEW_BIRTH) for cow in parity_4_cows]
        parity_5_calving_age = [cow.events.get_most_recent_date(animal_constants.NEW_BIRTH) for cow in parity_5_cows]
        parity_greater_than_5_calving_age = [
            cow.events.get_most_recent_date(animal_constants.NEW_BIRTH) for cow in parity_greater_than_5_cows
        ]

        parity_1_calving_age = [calving_age for calving_age in parity_1_calving_age if calving_age > 0]
        parity_2_calving_age = [calving_age for calving_age in parity_2_calving_age if calving_age > 0]
        parity_3_calving_age = [calving_age for calving_age in parity_3_calving_age if calving_age > 0]
        parity_4_calving_age = [calving_age for calving_age in parity_4_calving_age if calving_age > 0]
        parity_5_calving_age = [calving_age for calving_age in parity_5_calving_age if calving_age > 0]
        parity_greater_than_5_calving_age = [
            calving_age for calving_age in parity_greater_than_5_calving_age if calving_age > 0
        ]
        self.herd_statistics.avg_age_for_calving = {
            "1": (sum(parity_1_calving_age) / len(parity_1_calving_age)) if len(parity_1_calving_age) > 0 else 0,
            "2": (sum(parity_2_calving_age) / len(parity_2_calving_age)) if len(parity_2_calving_age) > 0 else 0,
            "3": (sum(parity_3_calving_age) / len(parity_3_calving_age)) if len(parity_3_calving_age) > 0 else 0,
            "4": (sum(parity_4_calving_age) / len(parity_4_calving_age)) if len(parity_4_calving_age) > 0 else 0,
            "5": (sum(parity_5_calving_age) / len(parity_5_calving_age)) if len(parity_5_calving_age) > 0 else 0,
            "greater_than_5": (
                (sum(parity_greater_than_5_calving_age) / len(parity_greater_than_5_calving_age))
                if len(parity_greater_than_5_calving_age) > 0
                else 0
            ),
        }

        parity_1_calving_to_pregnancy_time = [
            cow.reproduction.reproduction_statistics.calving_to_pregnancy_time for cow in parity_1_cows
        ]
        parity_2_calving_to_pregnancy_time = [
            cow.reproduction.reproduction_statistics.calving_to_pregnancy_time for cow in parity_2_cows
        ]
        parity_3_calving_to_pregnancy_time = [
            cow.reproduction.reproduction_statistics.calving_to_pregnancy_time for cow in parity_3_cows
        ]
        parity_4_calving_to_pregnancy_time = [
            cow.reproduction.reproduction_statistics.calving_to_pregnancy_time for cow in parity_4_cows
        ]
        parity_5_calving_to_pregnancy_time = [
            cow.reproduction.reproduction_statistics.calving_to_pregnancy_time for cow in parity_5_cows
        ]
        parity_greater_than_5_calving_to_pregnancy_time = [
            cow.reproduction.reproduction_statistics.calving_to_pregnancy_time for cow in parity_greater_than_5_cows
        ]

        parity_1_calving_to_pregnancy_time = [
            calving_to_pregnancy_time
            for calving_to_pregnancy_time in parity_1_calving_to_pregnancy_time
            if calving_to_pregnancy_time > 0
        ]
        parity_2_calving_to_pregnancy_time = [
            calving_to_pregnancy_time
            for calving_to_pregnancy_time in parity_2_calving_to_pregnancy_time
            if calving_to_pregnancy_time > 0
        ]
        parity_3_calving_to_pregnancy_time = [
            calving_to_pregnancy_time
            for calving_to_pregnancy_time in parity_3_calving_to_pregnancy_time
            if calving_to_pregnancy_time > 0
        ]
        parity_4_calving_to_pregnancy_time = [
            calving_to_pregnancy_time
            for calving_to_pregnancy_time in parity_4_calving_to_pregnancy_time
            if calving_to_pregnancy_time > 0
        ]
        parity_5_calving_to_pregnancy_time = [
            calving_to_pregnancy_time
            for calving_to_pregnancy_time in parity_5_calving_to_pregnancy_time
            if calving_to_pregnancy_time > 0
        ]
        parity_greater_than_5_calving_to_pregnancy_time = [
            calving_to_pregnancy_time
            for calving_to_pregnancy_time in parity_greater_than_5_calving_to_pregnancy_time
            if calving_to_pregnancy_time > 0
        ]
        self.herd_statistics.avg_calving_to_preg_time = {
            "1": (
                (sum(parity_1_calving_to_pregnancy_time) / len(parity_1_calving_to_pregnancy_time))
                if len(parity_1_calving_to_pregnancy_time) > 0
                else 0
            ),
            "2": (
                (sum(parity_2_calving_to_pregnancy_time) / len(parity_2_calving_to_pregnancy_time))
                if len(parity_2_calving_to_pregnancy_time) > 0
                else 0
            ),
            "3": (
                (sum(parity_3_calving_to_pregnancy_time) / len(parity_3_calving_to_pregnancy_time))
                if len(parity_3_calving_to_pregnancy_time) > 0
                else 0
            ),
            "4": (
                (sum(parity_4_calving_to_pregnancy_time) / len(parity_4_calving_to_pregnancy_time))
                if len(parity_4_calving_to_pregnancy_time) > 0
                else 0
            ),
            "5": (
                (sum(parity_5_calving_to_pregnancy_time) / len(parity_5_calving_to_pregnancy_time))
                if len(parity_5_calving_to_pregnancy_time) > 0
                else 0
            ),
            "greater_than_5": (
                (
                    sum(parity_greater_than_5_calving_to_pregnancy_time)
                    / len(parity_greater_than_5_calving_to_pregnancy_time)
                )
                if len(parity_greater_than_5_calving_to_pregnancy_time) > 0
                else 0
            ),
        }

        pc = Utility.percent_calculator(denominator)
        for parity in self.herd_statistics.num_cow_for_parity:
            self.herd_statistics.percent_cow_for_parity[parity] = pc(self.herd_statistics.num_cow_for_parity[parity])

    def _update_cow_milking_statistics(self) -> None:
        """
        Updates the herd's milking statistics.

        This method performs calculations for both lactating and dry cows and updates the `herd_statistics`.
        The metrics include:
            - average days in milk
            - daily milk production
            - milk fat content
            - milk protein content
            - voluntary waiting period statistics.

        Raises
        ------
        ValueError
            If any milk production, fat content, or protein content is detected
            from dry cows. An error entry is also added to the error log with
            details on the issue.

        """
        info_map = {
            "class": HerdManager.__class__.__name__,
            "function": HerdManager._update_cow_milking_statistics.__name__,
        }
        lactating_cows: list[Animal] = [cow for cow in self.cows if cow.is_milking]
        dry_cows: list[Animal] = [cow for cow in self.cows if not cow.is_milking]
        vwp_cows: list[Animal] = [cow for cow in self.cows if cow.days_in_milk < AnimalConfig.voluntary_waiting_period]
        self.herd_statistics.milking_cow_num = len(lactating_cows)
        self.herd_statistics.dry_cow_num = len(dry_cows)
        self.herd_statistics.vwp_cow_num = len(vwp_cows)

        self.herd_statistics.avg_days_in_milk = (
            (sum([cow.days_in_milk for cow in lactating_cows]) / len(lactating_cows)) if len(lactating_cows) > 0 else 0
        )

        self.herd_statistics.daily_milk_production = sum([cow.milk_production.daily_milk_produced for cow in self.cows])
        self.herd_statistics.herd_milk_fat_kg = sum([cow.milk_production.fat_content for cow in lactating_cows])
        self.herd_statistics.herd_milk_fat_percent = (
            (self.herd_statistics.herd_milk_fat_kg / self.herd_statistics.daily_milk_production) * 100
            if self.herd_statistics.daily_milk_production > 0
            else 0
        )
        self.herd_statistics.herd_milk_protein_kg = sum(
            cow.milk_production.true_protein_content for cow in lactating_cows
        )
        self.herd_statistics.herd_milk_protein_percent = (
            (self.herd_statistics.herd_milk_protein_kg / self.herd_statistics.daily_milk_production) * 100
            if self.herd_statistics.daily_milk_production > 0
            else 0
        )

        dry_cows_daily_milk_production = sum([cow.milk_production.daily_milk_produced for cow in dry_cows])
        dry_cows_milk_fat_kg = sum([cow.milk_production.fat_content for cow in dry_cows])
        dry_cows_milk_protein_kg = sum([cow.milk_production.true_protein_content for cow in dry_cows])
        if dry_cows_daily_milk_production > 0 or dry_cows_milk_fat_kg > 0 or dry_cows_milk_protein_kg > 0:
            self.om.add_error(
                "Dry cow milking error",
                "Unexpected milking from dry cows: "
                f"dry_cows_daily_milk_production should be <= 0 and got {dry_cows_daily_milk_production}, "
                f"AND dry_cows_milk_fat_kg must be <= 0 and got {dry_cows_milk_fat_kg},"
                f"AND dry_cows_milk_protein_kg must be <= 0 and got {dry_cows_milk_protein_kg}.",
                info_map,
            )
            raise ValueError("Unexpected milking from dry cows")

    def _update_cow_pregnancy_statistics(self) -> None:
        """
        Updates the pregnancy statistics for the cows in the herd.

        Notes
        -----
        This method calculates and updates the statistics related to pregnant cows, open (non-pregnant)
        cows, and the average number of days in pregnancy.

        """
        pregnant_cows: list[Animal] = [cow for cow in self.cows if cow.is_pregnant]
        self.herd_statistics.preg_cow_num = len(pregnant_cows)
        self.herd_statistics.open_cow_num = len(self.cows) - len(pregnant_cows)

        self.herd_statistics.avg_days_in_preg = (
            (sum([cow.days_in_pregnancy for cow in pregnant_cows]) / len(pregnant_cows))
            if len(pregnant_cows) > 0
            else 0
        )

    def _update_sold_and_died_cow_statistics(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Updates the herd statistics with details of cows that are sold or have died.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        Notes
        -----
        This method delegates to helper methods that record the culling age, per-cow removal information, cull
        reason counts, and the parity and lactation stage breakdowns for low production culls, acute sales, deaths,
        and total removals.

        """
        low_production_cows = [
            cow for cow in sold_and_died_cows if cow.cull_reason == animal_constants.LOW_PRODUCTION_CULL
        ]
        sold_cows = [cow for cow in sold_and_died_cows if cow.cull_reason != animal_constants.DEATH_CULL]
        acute_sale_cows = [cow for cow in sold_and_died_cows if cow.cull_reason == animal_constants.ACUTE_SALE_CULL]
        dead_cows = [cow for cow in sold_and_died_cows if cow.cull_reason == animal_constants.DEATH_CULL]

        self._update_cow_culling_age_statistics(sold_and_died_cows)
        self._record_sold_and_died_cows_info(sold_and_died_cows)
        self._update_cull_reason_counts(sold_and_died_cows)
        self._update_low_production_sale_statistics(low_production_cows)
        self._update_sold_cow_statistics(sold_cows)
        self._update_acute_sale_statistics(acute_sale_cows)
        self._update_total_removal_parity_statistics(sold_and_died_cows)
        self._update_death_statistics(dead_cows)
        self._update_removal_by_lactation_stage_statistics(acute_sale_cows + dead_cows)
        self._update_removal_production_statistics(sold_and_died_cows)
        self._update_parity_culling_stats_range(sold_and_died_cows)
        self._calculate_cull_reason_percentages()

    @staticmethod
    def _get_parity_suffix(parity: int) -> str:
        """
        Maps a parity number to the suffix used in the parity-specific herd statistics attribute names.

        Parameters
        ----------
        parity : int
            Number of calves the cow has had.

        Returns
        -------
        str
            "1" for parity 1, "2" for parity 2, and "3_plus" otherwise.

        """
        if parity == 1:
            return "1"
        if parity == 2:
            return "2"
        return "3_plus"

    def _update_cow_culling_age_statistics(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Updates the cow count, herd exit count, and running average culling age for cows leaving the herd.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        """
        sum_cow_culling_age = self.herd_statistics.avg_cow_culling_age * self.herd_statistics.cow_herd_exit_num + sum(
            [cow.days_born for cow in sold_and_died_cows]
        )
        self.herd_statistics.cow_num -= len(sold_and_died_cows)
        self.herd_statistics.cow_herd_exit_num += len(sold_and_died_cows)
        self.herd_statistics.avg_cow_culling_age = (
            (sum_cow_culling_age / self.herd_statistics.cow_herd_exit_num)
            if self.herd_statistics.cow_herd_exit_num > 0
            else 0
        )

    def _record_sold_and_died_cows_info(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Appends a record for each sold or dead cow to the herd statistics.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        """
        self.herd_statistics.sold_and_died_cows_info += [
            SoldAnimalTypedDict(
                id=cow.id,
                animal_type=cow.animal_type.value,
                sold_at_day=cow.sold_at_day if cow.sold_at_day is not None else cow.dead_at_day,
                body_weight=cow.body_weight,
                cull_reason=cow.cull_reason,
                days_in_milk=cow.days_in_milk,
                parity=cow.reproduction.calves,
                genetic_history=str(cow.genetic_history),
            )
            for cow in sold_and_died_cows
        ]

    def _update_cull_reason_counts(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Increments the count of each tracked cull reason by the number of removed cows with that reason.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        """
        for cull_reason in self.herd_statistics.cull_reason_stats.keys():
            self.herd_statistics.cull_reason_stats[cull_reason] += len(
                [cow for cow in sold_and_died_cows if cow.cull_reason == cull_reason]
            )

    def _update_low_production_sale_statistics(self, low_production_cows: list[Animal]) -> None:
        """
        Updates the counts, running averages, and parity breakdown for cows culled due to low production.

        Parameters
        ----------
        low_production_cows : list[Animal]
            A list of cows that were culled due to low production.

        """
        low_production_cow_count = len(low_production_cows)
        previous_count = self.herd_statistics.sold_cow_low_production_num
        total_low_production_cow_count = previous_count + low_production_cow_count

        if low_production_cow_count > 0:
            for attribute, values in (
                (
                    "milk_production_at_low_production_sale_avg",
                    [cow.milk_production.daily_milk_produced for cow in low_production_cows],
                ),
                (
                    "days_in_milk_at_low_production_sale_avg",
                    [cow.days_in_milk for cow in low_production_cows],
                ),
                (
                    "parity_at_low_production_sale_avg",
                    [cow.reproduction.calves for cow in low_production_cows],
                ),
                (
                    "days_pregnant_at_low_production_sale_avg",
                    [cow.days_in_pregnancy for cow in low_production_cows],
                ),
            ):
                previous_average = getattr(self.herd_statistics, attribute)
                if previous_average is None:
                    new_average = sum(values) / low_production_cow_count
                else:
                    new_average = (previous_average * previous_count + sum(values)) / total_low_production_cow_count
                setattr(self.herd_statistics, attribute, new_average)

        self.herd_statistics.sold_cow_low_production_num = total_low_production_cow_count

        self.herd_statistics.sold_cow_low_production_parity_1 += sum(
            cow.reproduction.calves == 1 for cow in low_production_cows
        )
        self.herd_statistics.sold_cow_low_production_parity_2 += sum(
            cow.reproduction.calves == 2 for cow in low_production_cows
        )
        self.herd_statistics.sold_cow_low_production_parity_3_plus += sum(
            cow.reproduction.calves >= 3 for cow in low_production_cows
        )

    def _update_sold_cow_statistics(self, sold_cows: list[Animal]) -> None:
        """
        Appends a record for each sold cow and updates the sold cow count.

        Parameters
        ----------
        sold_cows : list[Animal]
            A list of cows that were sold (excluding cows that died).

        """
        self.herd_statistics.sold_cows_info += [
            SoldAnimalTypedDict(
                id=cow.id,
                animal_type=cow.animal_type.value,
                sold_at_day=cow.sold_at_day,
                body_weight=cow.body_weight,
                cull_reason=cow.cull_reason,
                days_in_milk=cow.days_in_milk,
                parity=cow.reproduction.calves,
                genetic_history=str(cow.genetic_history),
            )
            for cow in sold_cows
        ]
        self.herd_statistics.sold_cow_num += len(sold_cows)

    def _update_acute_sale_statistics(self, acute_sale_cows: list[Animal]) -> None:
        """
        Updates the parity and lactation stage counts for cows removed through acute sales.

        Parameters
        ----------
        acute_sale_cows : list[Animal]
            A list of cows that were removed through acute sales.

        """
        self.herd_statistics.acute_sale_cows_parity_1 += sum(cow.reproduction.calves == 1 for cow in acute_sale_cows)
        self.herd_statistics.acute_sale_cows_parity_2 += sum(cow.reproduction.calves == 2 for cow in acute_sale_cows)
        self.herd_statistics.acute_sale_cows_parity_3_plus += sum(
            cow.reproduction.calves >= 3 for cow in acute_sale_cows
        )
        self.herd_statistics.fresh_cow_acute_sales += sum(0 < cow.days_in_milk < 50 for cow in acute_sale_cows)
        self.herd_statistics.other_cow_acute_sales += sum(50 <= cow.days_in_milk for cow in acute_sale_cows)

    def _update_total_removal_parity_statistics(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Updates the parity counts for all cows removed from the herd.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        """
        self.herd_statistics.total_cow_removals_parity_1 += sum(
            cow.reproduction.calves == 1 for cow in sold_and_died_cows
        )
        self.herd_statistics.total_cow_removals_parity_2 += sum(
            cow.reproduction.calves == 2 for cow in sold_and_died_cows
        )
        self.herd_statistics.total_cow_removals_parity_3_plus += sum(
            cow.reproduction.calves >= 3 for cow in sold_and_died_cows
        )

    def _update_death_statistics(self, dead_cows: list[Animal]) -> None:
        """
        Updates the parity and lactation stage counts for cows that died.

        Parameters
        ----------
        dead_cows : list[Animal]
            A list of cows that died.

        """
        self.herd_statistics.cow_deaths_parity_1 += sum(cow.reproduction.calves == 1 for cow in dead_cows)
        self.herd_statistics.cow_deaths_parity_2 += sum(cow.reproduction.calves == 2 for cow in dead_cows)
        self.herd_statistics.cow_deaths_parity_3_plus += sum(cow.reproduction.calves >= 3 for cow in dead_cows)
        self.herd_statistics.fresh_cow_deaths += sum(0 < cow.days_in_milk < 50 for cow in dead_cows)
        self.herd_statistics.other_cow_deaths += sum(50 <= cow.days_in_milk for cow in dead_cows)

        for cow in dead_cows:
            if cow.days_in_milk == 0:
                continue

            removal_category = "fresh" if cow.days_in_milk < 50 else "other"
            parity_suffix = self._get_parity_suffix(cow.reproduction.calves)
            attribute = f"{removal_category}_cow_deaths_parity_{parity_suffix}"

            setattr(
                self.herd_statistics,
                attribute,
                getattr(self.herd_statistics, attribute) + 1,
            )

    def _update_removal_by_lactation_stage_statistics(self, acute_sale_and_dead_cows: list[Animal]) -> None:
        """
        Updates the fresh/other removal counts by parity for acute sale and dead cows that were in milk.

        Parameters
        ----------
        acute_sale_and_dead_cows : list[Animal]
            A list of cows that were removed through acute sales or died.

        """
        removed_cows = [cow for cow in acute_sale_and_dead_cows if cow.days_in_milk > 0]

        for cow in removed_cows:
            parity_suffix = self._get_parity_suffix(cow.reproduction.calves)
            removal_category = "fresh" if 0 < cow.days_in_milk < 50 else "other"

            attribute = f"{removal_category}_cow_removals_parity_{parity_suffix}"
            setattr(
                self.herd_statistics,
                attribute,
                getattr(self.herd_statistics, attribute) + 1,
            )

    def _update_removal_production_statistics(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Updates milk production and days carrying calf (DCC) totals and averages at removal.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        """
        for cow in sold_and_died_cows:
            self.herd_statistics.milk_production_at_removal_sum += cow.milk_production.daily_milk_produced
            self.herd_statistics.milk_production_at_removal_count += 1
        if sold_and_died_cows:
            self.herd_statistics.dcc_at_removal_sum += sum(cow.days_in_pregnancy for cow in sold_and_died_cows)
            self.herd_statistics.dcc_at_removal_count += len(sold_and_died_cows)

            self.herd_statistics.average_dcc_at_removal = (
                self.herd_statistics.dcc_at_removal_sum / self.herd_statistics.dcc_at_removal_count
            )

    def _update_parity_culling_stats_range(self, sold_and_died_cows: list[Animal]) -> None:
        """
        Updates the culling counts for each parity bucket.

        Parameters
        ----------
        sold_and_died_cows : list[Animal]
            A list of cows that were either sold or died.

        """
        for parity in self.herd_statistics.parity_culling_stats_range.keys():
            if parity == "greater_than_5":
                culled_cows_with_current_parity = [cow for cow in sold_and_died_cows if cow.reproduction.calves > 5]
            else:
                current_parity = int(parity)
                culled_cows_with_current_parity = [
                    cow for cow in sold_and_died_cows if cow.reproduction.calves == current_parity
                ]
            self.herd_statistics.parity_culling_stats_range[parity] += len(culled_cows_with_current_parity)

    def _update_sold_heiferII_statistics(self, sold_heiferIIs: list[Animal]) -> None:
        """
        Updates sold heiferII statistics in the herd statistics.

        Parameters
        ----------
        sold_heiferIIs : list[Animal]
            A list of heiferII animals that have been sold.

        Notes
        -----
        This method updates the herd's statistical values relating to sold heiferIIs.
        The updates include incrementing the number of sold heiferIIs, appending details
        about each sold heiferII, and calculating the average heiferII culling age.

        """
        sum_heifer_culling_age = (
            self.herd_statistics.avg_heifer_culling_age * self.herd_statistics.sold_heiferII_num
        ) + sum([heiferII.days_born for heiferII in sold_heiferIIs])

        self.herd_statistics.sold_heiferII_num += len(sold_heiferIIs)
        self.herd_statistics.sold_heiferIIs_info += [
            SoldAnimalTypedDict(
                id=heiferII.id,
                animal_type=heiferII.animal_type.value,
                sold_at_day=heiferII.sold_at_day,
                body_weight=heiferII.body_weight,
                cull_reason="NA",
                days_in_milk="NA",
                parity="NA",
                genetic_history=str(heiferII.genetic_history),
            )
            for heiferII in sold_heiferIIs
        ]
        self.herd_statistics.avg_heifer_culling_age = (
            (sum_heifer_culling_age / self.herd_statistics.sold_heiferII_num)
            if self.herd_statistics.sold_heiferII_num > 0
            else 0
        )

    def _update_sold_newborn_calf_statistics(self, sold_newborn_calves: list[Animal]) -> None:
        """
        Updates the statistics of sold newborn calves in the herd statistics.

        Parameters
        ----------
        sold_newborn_calves : list[Animal]
            A list of newborn calves that were sold.

        Notes
        -----
        It increments the count of sold calves, increments the counts of sold calves by category (dairy male,
        dairy female, and beef), and appends detailed information about each sold newborn calf to the
        corresponding statistics. Calves bred from beef semen are counted as beef regardless of sex.

        """
        self.herd_statistics.sold_calf_num += len(sold_newborn_calves)
        for calf in sold_newborn_calves:
            if calf.bred_from_semen == SemenType.BEEF:
                self.herd_statistics.beef_sold_calf_num += 1
            elif calf.sex == Sex.MALE:
                self.herd_statistics.dairy_male_sold_calf_num += 1
            else:
                self.herd_statistics.dairy_female_sold_calf_num += 1
        self.herd_statistics.sold_calves_info += [
            SoldAnimalTypedDict(
                id=calf.id,
                animal_type=calf.animal_type.value,
                sold_at_day=calf.sold_at_day,
                body_weight=calf.body_weight,
                cull_reason="NA",
                days_in_milk="NA",
                parity="NA",
                genetic_history=str(calf.genetic_history) if calf.genetic_history else "NA",
            )
            for calf in sold_newborn_calves
        ]

    def _update_cow_reproduction_statistics(self) -> None:
        """Updates the reproduction statistics of cows in the herd."""
        self.herd_statistics.GnRH_injection_num = sum(
            [cow.reproduction.reproduction_statistics.GnRH_injections for cow in self.cows]
        )
        self.herd_statistics.PGF_injection_num = sum(
            [cow.reproduction.reproduction_statistics.PGF_injections for cow in self.cows]
        )
        self.herd_statistics.CIDR_count = sum(
            [cow.reproduction.reproduction_statistics.CIDR_injections for cow in self.cows]
        )
        self.herd_statistics.preg_check_num = sum(
            [cow.reproduction.reproduction_statistics.pregnancy_diagnoses for cow in self.cows]
        )
        self.herd_statistics.semen_num = sum(
            [cow.reproduction.reproduction_statistics.semen_number for cow in self.cows]
        )
        self.herd_statistics.ai_num = sum([cow.reproduction.reproduction_statistics.AI_times for cow in self.cows])
        self.herd_statistics.ed_period = len(
            [cow for cow in self.cows if cow.reproduction.reproduction_statistics.ED_days > 0]
        )
        self.herd_statistics.avg_calving_interval = (
            sum([cow.reproduction.calving_interval for cow in self.cows]) / len(self.cows) if len(self.cows) > 0 else 0
        )

    def _update_heifer_reproduction_statistics(self) -> None:
        """Updates the reproduction statistics of heifers in the herd."""
        self.herd_statistics.GnRH_injection_num_h = sum(
            [heiferII.reproduction.reproduction_statistics.GnRH_injections for heiferII in self.heiferIIs]
        )
        self.herd_statistics.PGF_injection_num_h = sum(
            [heiferII.reproduction.reproduction_statistics.PGF_injections for heiferII in self.heiferIIs]
        )
        self.herd_statistics.CIDR_count = sum(
            [heiferII.reproduction.reproduction_statistics.CIDR_injections for heiferII in self.heiferIIs]
        )
        self.herd_statistics.preg_check_num_h = sum(
            [heiferII.reproduction.reproduction_statistics.pregnancy_diagnoses for heiferII in self.heiferIIs]
        )
        self.herd_statistics.semen_num_h = sum(
            [heiferII.reproduction.reproduction_statistics.semen_number for heiferII in self.heiferIIs]
        )
        self.herd_statistics.ai_num_h = sum(
            [heiferII.reproduction.reproduction_statistics.AI_times for heiferII in self.heiferIIs]
        )
        self.herd_statistics.ed_period_h = len(
            [heiferII for heiferII in self.heiferIIs if heiferII.reproduction.reproduction_statistics.ED_days > 0]
        )
        pregnant_heiferIIs = [heiferII for heiferII in self.heiferIIs if heiferII.is_pregnant]
        self.herd_statistics.avg_breeding_to_preg_time = (
            sum([heiferII.reproduction.breeding_to_preg_time for heiferII in pregnant_heiferIIs])
            / len(pregnant_heiferIIs)
            if len(pregnant_heiferIIs) > 0
            else 0
        )

    def _update_average_mature_body_weight(self) -> None:
        """Updates the average mature body weight of the animals in the herd."""
        all_animals: list[Animal] = self.calves + self.heiferIs + self.heiferIIs + self.heiferIIIs + self.cows
        self.herd_statistics.avg_mature_body_weight = (
            sum([animal.mature_body_weight for animal in all_animals]) / len(all_animals) if len(all_animals) > 0 else 0
        )

    def _update_average_cow_body_weight(self) -> None:
        """Updates the average body weight of cows in the herd."""
        self.herd_statistics.avg_cow_body_weight = (
            sum([cow.body_weight for cow in self.cows]) / len(self.cows) if len(self.cows) > 0 else 0
        )

    def _update_average_cow_parity(self) -> None:
        """Updates the average cow parity number in the herd statistics."""
        self.herd_statistics.avg_parity_num = (
            sum([cow.reproduction.calves for cow in self.cows]) / len(self.cows) if len(self.cows) > 0 else 0
        )

    def report_ration_interval_data(self, simulation_day: int) -> None:
        """Reports the ration interval data for the herd."""
        for pen in self.all_pens:
            if not pen.is_populated:
                continue

            pen_base_name = f"{pen.animal_combination.name}_PEN_{pen.id}"
            average_nutrition_supply = pen.average_nutrition_supply
            total_dry_matter = average_nutrition_supply.dry_matter
            num_animals = len(pen.animals_in_pen)

            AnimalModuleReporter.report_ration_per_animal(
                pen_base_name, pen.ration, total_dry_matter, num_animals, simulation_day
            )
            AnimalModuleReporter.report_nutrient_amounts(
                pen_base_name, average_nutrition_supply, num_animals, simulation_day
            )
            AnimalModuleReporter.report_me_diet(
                pen_base_name, average_nutrition_supply.metabolizable_energy, num_animals, simulation_day
            )

            if pen.animal_combination != AnimalCombination.CALF:
                AnimalModuleReporter.report_average_nutrient_requirements(
                    pen_base_name,
                    pen.average_nutrition_requirements,
                    pen.average_body_weight,
                    pen.average_milk_production_reduction,
                    num_animals,
                    simulation_day,
                )
                AnimalModuleReporter.report_average_nutrient_evaluation_results(
                    pen_base_name, pen.average_nutrition_evaluation, simulation_day
                )

    def _update_total_enteric_methane(self, digestive_outputs: list[dict[AnimalType, dict[str, float]]]) -> None:
        """Update the amount of total enteric methane in the herd statistics."""
        for methane_emission in digestive_outputs:
            for animal_type in methane_emission:
                if animal_type in self.herd_statistics.total_enteric_methane:
                    current_totals = self.herd_statistics.total_enteric_methane[animal_type]
                    new_emissions = methane_emission[animal_type]

                    all_keys = set(current_totals.keys()) | set(new_emissions.keys())
                    self.herd_statistics.total_enteric_methane[animal_type] = {
                        k: float(current_totals.get(k, 0) + new_emissions.get(k, 0)) for k in all_keys
                    }

    def _initialize_pregnancy_for_pregnant_animals_entering_the_herd(
        self, animals: list[Animal], time: RufasTime
    ) -> None:
        """
        Assign a random embryo sex to pregnant animals imported into the herd.

        Parameters
        ----------
        animals : list[Animal]
            Pregnant animals entering the herd whose embryo sex has not yet
            been determined.
        time : RufasTime
            RufasTime object containing the current simulation day.
        """
        for animal in animals:
            if animal.is_pregnant:
                if not animal.reproduction.repro_state_manager.is_in(ReproStateEnum.PREGNANT):
                    animal.reproduction.repro_state_manager.enter(ReproStateEnum.PREGNANT, keep_existing=True)
                animal.reproduction.semen_type = SemenType.USER_DEFINED
                animal.reproduction.embryo_sex = animal.reproduction.determine_embryo_sex()
                log_message = (
                    f"Assigned semen type {SemenType.USER_DEFINED.name} and sex {animal.reproduction.embryo_sex} "
                    f"for pregnant {animal.animal_type.name} entering the herd on day {time.simulation_day} "
                    f"based on a user-defined male calf rate of {AnimalConfig.user_defined_male_calf_rate}."
                )
                OutputManager().add_log(
                    "Imported pregnant cow assignment",
                    log_message,
                    {
                        "class": self.__class__.__name__,
                        "function": self._initialize_pregnancy_for_pregnant_animals_entering_the_herd.__name__,
                    },
                )
                animal.events.add_event(animal.days_born, time.simulation_day, log_message)

    def update_herd_305_day_milk_yields(self) -> None:
        """Refresh each cow's 305-day milk yield estimate (used by reporting and culling)."""
        for cow in self.cows:
            cow.update_305_day_milk_yield()
