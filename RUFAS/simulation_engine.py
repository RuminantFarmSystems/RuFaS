# !/usr/bin/env python3

from enum import Enum
import time as timer
from datetime import date, timedelta
from typing import Any

from RUFAS.EEE.EEE_manager import EEEManager
from RUFAS.EEE.emissions import EmissionsEstimator
from RUFAS.biophysical.animal.animal_module_reporter import AnimalModuleReporter
from RUFAS.biophysical.animal.digestive_system.manure_excretion_calculator import ManureExcretionCalculator
from RUFAS.biophysical.animal.herd_manager import HerdManager
from RUFAS.biophysical.feed_storage.feed_manager import FeedManager
from RUFAS.data_structures.animal_to_manure_connection import DailyManureSupplier, ManureStream
from RUFAS.data_structures.crop_soil_to_feed_storage_connection import HarvestedCrop
from RUFAS.data_structures.feed_storage_to_animal_connection import (
    RUFAS_ID,
    AvailableFeedsBuilder,
    FeedFulfillmentResults,
    IdealFeeds,
    NutrientStandard,
    RequestedFeed,
    TotalInventory,
)
from RUFAS.data_structures.manure_to_crop_soil_connection import FieldManureSupplier, ManureEventNutrientRequestResults
from RUFAS.input_manager import InputManager
from RUFAS.output_manager import OutputManager
from RUFAS.biophysical.field.manager.field_manager import FieldManager
from RUFAS.biophysical.manure.manure_manager import ManureManager
from RUFAS.rufas_time import RufasTime
from RUFAS.weather import Weather

DEFAULT_FEED_DEGRADATIONS_PROCESSING_INTERVAL = 30


class SimulationType(Enum):
    """
    An enumeration for the different types of simulations that can be run in RuFaS.

    Attributes
    ----------
    FULL_FARM : str
        Represents a full farm simulation with all sub-modules active.
    FIELD_AND_FEED : str
        Represents a simulation that includes only field and feed modules, no animal and manure modules.
    ANIMALS_ONLY : str
        Represents a simulation that only simulates animals, no other biophysical modules.
    MANURE_ONLY : str
        Represents a simulation that only simulates manure processing, no other biophysical modules.
    """

    FULL_FARM = "full_farm"
    FIELD_AND_FEED = "field_and_feed"
    FIELD_ONLY = "field_only"
    ANIMALS_ONLY = "animals_only"
    MANURE_ONLY = "manure_only"
    FEED_ONLY = "feed_only"

    @property
    def simulate_animals(self) -> bool:
        """Return whether this simulation type includes the animal module."""
        return self in self._animal_simulation_types()

    @property
    def simulate_manure(self) -> bool:
        """Return whether this simulation type includes the manure module."""
        return self in self._manure_simulation_types()

    @property
    def simulate_fields(self) -> bool:
        """Return whether this simulation type includes the crop, soil, and field module."""
        return self in self._fields_simulation_types()

    @property
    def simulate_feed(self) -> bool:
        """Return whether this simulation type includes the feed module."""
        return self in self._feed_simulation_types()

    @classmethod
    def _animal_simulation_types(cls) -> set["SimulationType"]:
        """Return the set of simulation types that simulate animals."""
        return {
            cls.FULL_FARM,
            cls.ANIMALS_ONLY,
        }

    @classmethod
    def _manure_simulation_types(cls) -> set["SimulationType"]:
        """Return the set of simulation types that simulate manure processing."""
        return {
            cls.FULL_FARM,
            cls.MANURE_ONLY,
        }

    @classmethod
    def _fields_simulation_types(cls) -> set["SimulationType"]:
        """Return the set of simulation types that simulate crops, soil, and fields."""
        return {cls.FULL_FARM, cls.FIELD_AND_FEED, cls.FIELD_ONLY}

    @classmethod
    def _feed_simulation_types(cls) -> set["SimulationType"]:
        """Return the set of simulation types that simulate feed storage and management."""
        return {cls.FULL_FARM, cls.FIELD_AND_FEED, cls.FEED_ONLY}

    @classmethod
    def get_simulation_type(cls, simulation_type: str) -> "SimulationType":
        """
        Gets the simulation type.

        Parameters
        ----------
        simulation_type : str
            The type of simulation as a string.

        Raises
        ------
        ValueError
            If the simulation type is not recognized.
        """
        try:
            return cls(simulation_type)
        except ValueError as ve:
            valid_simulation_types = ", ".join([e.value for e in cls])
            raise ValueError(
                f"Unknown simulation type: {simulation_type}. Expected one of: {valid_simulation_types}."
            ) from ve


class SimulationEngine:
    """
    The SimulationEngine class is responsible for orchestrating the entire simulation
    process for RuFaS. It manages the simulation's lifecycle, advancing time, executing daily
    and annual routines, and logging simulation progress.

    Attributes
    ----------
    om : OutputManager
        An instance of OutputManager.
    im : InputManager
        An instnace of InputManager.
    simulation_type : SimulationType
        The type of simulation that will be run.
    simulate_animals : bool
        Whether or not the simulation will have a HerdManager.
    simulate_fields : bool
        Whether or not the simulation will have a FieldManager.
    simulate_manure : bool
        Whether or not the simulation will have a ManureManager.
    simulate_feed : bool
        Whether or not the simulation will have a FeedManager.
    _simulation_type_to_daily_simulation_function : dict[SimulationType, Callable]
        A dictionary mapping the simulation type to the appropriate daily simulation function.
    time : RufasTime
        The RufasTime object that contains methods for accessing and manipulating the simulation time.
    weather : Weather
        The weather object that contains the weather data.
    emissions_estimator : EmissionsEstimator
        The engine used to estimate emissions associated with purchased feeds used for animals.
    field_manager: FieldManager
        The FieldManager object that manages all fields in the simulation.
    feed_manager: FeedManager
        The FeedManager object that stores the information for the feeds managed by the farm
        and the methods for storage.
    herd_manager: HerdManager
        The HerdManager object that manages all animal in the herd.
    manure_manager: ManureManager
        The ManureManager object that sets up and manages different manure management components including manure
        handlers, reception pits, manure separators, and manure storage treatments.
    daily_manure_supplier : DailyManureSupplier
        The supplier of the user-defined manure streams that enter the manure module every day when animals are
        not simulated.
    available_feeds : list[Feed]
        The feeds set to be available for the simulation in the feed input.
    max_daily_feed_recalculation_interval : timedelta
        The interval on which `max_daily_feed_recalculation` should occur.
    next_max_daily_feed_recalculation : datetime
        The date on which the next max daily feed recalculation should occur.
    feed_degradations_interval_length : timedelta
        The interval on which feed degradations should occur.
    next_degredations_process : datetime
        The date on which the next feed degradations processing should occur.
    ration_formulation_interval_length : timedelta
        The interval on which ration reformulation should occur.
    next_ration_reformulation : datetime
        The date on which the next ration reformulation should occur.
    is_ration_defined_by_user : bool
        Whether or not the ration is user-defined.
    """

    def __init__(self, simulation_type: SimulationType) -> None:
        """
        Initializes the simulation engine.
        """
        self.om = OutputManager()
        self.im = InputManager()
        self.time = RufasTime()
        self.simulation_type = simulation_type
        self.simulate_animals = self.simulation_type.simulate_animals
        self.simulate_fields = self.simulation_type.simulate_fields
        self.simulate_manure = self.simulation_type.simulate_manure
        self.simulate_feed = self.simulation_type.simulate_feed
        self._simulation_type_to_daily_simulation_function = {
            SimulationType.FULL_FARM: self._execute_full_farm_daily_simulation,
            SimulationType.FIELD_AND_FEED: self._execute_field_and_feed_daily_simulation,
            SimulationType.FIELD_ONLY: self._execute_field_only_simulation,
            SimulationType.ANIMALS_ONLY: self._execute_animals_only_daily_simulation,
            SimulationType.MANURE_ONLY: self._execute_manure_only_daily_simulation,
            SimulationType.FEED_ONLY: self._execute_feed_only_daily_simulation,
        }

        overrides = self.im.get_data("config.research_overrides") or {}
        manure_ph_override = overrides.get("manure_ph")
        barn_temperature_override = overrides.get("barn_temperature")
        air_temperature_override = overrides.get("air_temperature")

        from RUFAS.biophysical.manure.manure_constants import ManureConstants

        ORIGINAL_HOUSING_PH = ManureConstants.DEFAULT_PH_FOR_HOUSING_AMMONIA
        ORIGINAL_STORAGE_PH = ManureConstants.DEFAULT_STORED_MANURE_PH

        ManureConstants.DEFAULT_PH_FOR_HOUSING_AMMONIA = (
            ORIGINAL_HOUSING_PH if manure_ph_override is None else manure_ph_override
        )
        ManureConstants.DEFAULT_STORED_MANURE_PH = (
            ORIGINAL_STORAGE_PH if manure_ph_override is None else manure_ph_override
        )
        ManureConstants.BARN_TEMPERATURE_OVERRIDE = (
            barn_temperature_override if barn_temperature_override is not None else None)
        ManureConstants.AIR_TEMPERATURE_OVERRIDE = (
            air_temperature_override if air_temperature_override is not None else None)
        self._setup_simulation_modules()

    def _setup_simulation_modules(self) -> None:
        """
        Instantiates the requested biophysical modules based on simulation type.
        """
        overrides = self.im.get_data("config.research_overrides") or {}
        manure_ph_override = overrides.get("manure_ph")
        barn_temperature_override = overrides.get("barn_temperature")
        air_temperature_override = overrides.get("air_temperature")
        if overrides is not None:
            print("overrides in place")

        weather_data: dict[str, list[int | float]] = self.im.get_data("weather")
        self.om.time = self.time
        self.weather = Weather(weather_data, self.time)
        self.weather.air_temperature_override = air_temperature_override
        self.weather.barn_temperature_override = barn_temperature_override
        self.emissions_estimator: EmissionsEstimator = EmissionsEstimator(
            simulate_animals=self.simulate_animals,
            simulate_feed=self.simulate_feed,
            simulate_fields=self.simulate_fields,
            simulate_manure=self.simulate_manure,
        )

        if self.simulate_fields:
            field_data = self._gather_field_data()
            self.field_manager: FieldManager = FieldManager(field_data)

        if self.simulate_animals or self.simulate_feed:
            feeds_config = self.im.get_data("feed")
            nutrient_standard = NutrientStandard(self.im.get_data("config.nutrient_standard"))
            self.available_feeds = AvailableFeedsBuilder.setup_available_feeds(feeds_config, nutrient_standard)

        if self.simulate_feed:
            feed_storage_configs = self.im.get_data("feed_storage_configurations")
            feed_storage_instances = self.im.get_data("feed_storage_instances")
            self.feed_manager: FeedManager = FeedManager(
                feeds_config,
                self.available_feeds,
                feed_storage_configs,
                feed_storage_instances,
            )
            self.feed_manager.stock_initial_storage_inventory(self._gather_initial_feed_storage_inventory(), self.time)
            feed_manager_available_feed_ids = [feed.rufas_id for feed in self.available_feeds]
            self.emissions_estimator.check_available_purchased_feed_data(feed_manager_available_feed_ids)
            max_daily_feed_recalculations_per_year: int = feeds_config["ration_formulation_parameters"][
                "max_daily_feed_recalculations_per_year"
            ]
            self.max_daily_feed_recalculation_interval = timedelta(
                days=round(365 / max_daily_feed_recalculations_per_year)
            )
            self.next_max_daily_feed_recalculation = self.time.current_date + self.max_daily_feed_recalculation_interval
            self.feed_degradations_interval_length = timedelta(days=DEFAULT_FEED_DEGRADATIONS_PROCESSING_INTERVAL)
            self.next_degradations_processing = self.time.current_date.date()

        if self.simulate_animals:
            ration_config = self.im.get_data("animal.ration")
            ration_interval_length = ration_config["formulation_interval"]
            self.ration_formulation_interval_length = timedelta(days=ration_interval_length)
            self.next_ration_reformulation = self.time.current_date.date()
            self.is_ration_defined_by_user = ration_config["user_input"]

            self.herd_manager: HerdManager = HerdManager(
                self.weather,
                self.time,
                is_ration_defined_by_user=self.is_ration_defined_by_user,
                available_feeds=self.available_feeds,
            )

        if self.simulate_manure:
            self.manure_manager: ManureManager = ManureManager(
                self.weather.intercept_mean_temp, self.weather.phase_shift, self.weather.amplitude
            )

            if not self.simulate_animals:
                self.daily_manure_supplier: DailyManureSupplier = DailyManureSupplier(
                    self._gather_daily_manure_supply()
                )

    def _gather_daily_manure_supply(self) -> list[dict[str, Any]]:
        """
        Gathers the configurations of the manure streams that enter the manure module on every simulation day.

        All daily manure supply input files are combined.

        Returns
        -------
        list[dict[str, Any]]
            The configurations of the daily manure streams.

        Raises
        ------
        ValueError
            If no daily manure supply input files are found. Without the animal module, nothing else can put manure
            into the manure system, so the simulation stops before it starts rather than running with empty
            processors.
        """
        info_map = {
            "class": SimulationEngine.__name__,
            "function": SimulationEngine._gather_daily_manure_supply.__name__,
        }
        daily_manure_supply_names: list[str] = self.im.get_data_keys_by_properties("daily_manure_supply_properties")
        if not daily_manure_supply_names:
            self.om.add_error(
                "No daily manure supply input files.",
                "There are no animals to produce manure, so a daily manure supply input is required for manure to "
                "enter the manure system.",
                info_map,
            )
            raise ValueError("A simulation without animals requires at least one daily manure supply input file.")

        daily_manure_stream_configs: list[dict[str, Any]] = []
        for daily_manure_supply_name in daily_manure_supply_names:
            daily_manure_supply_data: dict[str, list[dict[str, Any]]] = self.im.get_data(daily_manure_supply_name)
            daily_manure_stream_configs.extend(daily_manure_supply_data["daily_manure_streams"])
        return daily_manure_stream_configs

    def _gather_initial_feed_storage_inventory(self) -> dict[str, dict[str, float]]:
        """
        Gathers the initial inventory that feed storages hold when the simulation starts.

        All initial feed storage inventory input files are combined. Logs a warning if fields are not simulated and no
        initial inventory input files are found, since without harvests the feed storages would then stay empty for the
        whole simulation.

        Returns
        -------
        dict[str, dict[str, float]]
            The dry matter mass and composition each storage holds when the simulation starts, keyed by storage
            instance name. Empty if no initial inventory inputs are provided.
        """
        info_map = {
            "class": SimulationEngine.__name__,
            "function": SimulationEngine._gather_initial_feed_storage_inventory.__name__,
        }
        initial_inventory_names: list[str] = self.im.get_data_keys_by_properties(
            "initial_feed_storage_inventory_properties"
        )
        if not initial_inventory_names and not self.simulate_fields:
            self.om.add_warning(
                "No initial feed storage inventory input files.",
                "All feed storages will start the simulation empty, and there are no fields to harvest crops from.",
                info_map,
            )

        initial_inventory_by_storage_name: dict[str, dict[str, float]] = {}
        for initial_inventory_name in initial_inventory_names:
            initial_inventory_data: dict[str, list[dict[str, Any]]] = self.im.get_data(initial_inventory_name)
            for storage_inventory in initial_inventory_data["initial_inventory"]:
                storage_inventory = dict(storage_inventory)
                storage_name = str(storage_inventory.pop("storage_name"))
                if storage_name in initial_inventory_by_storage_name:
                    self.om.add_warning(
                        "Duplicate storage in initial feed storage inventory",
                        f"Initial inventory for storage '{storage_name}' is specified more than once. Only the first "
                        "specification will be stocked.",
                        info_map,
                    )
                    continue
                initial_inventory_by_storage_name[storage_name] = storage_inventory
        return initial_inventory_by_storage_name

    def _gather_field_data(self) -> dict[str, dict[str, Any]]:
        """
        Gathers configuration data for all fields from the InputManager.

        Logs a warning if no field input files are found.

        Returns
        -------
        dict[str, dict[str, Any]]
            Mapping of field names to their configuration data.
        """
        info_map = {"class": SimulationEngine.__name__, "function": SimulationEngine._gather_field_data.__name__}
        field_names: list[str] = self.im.get_data_keys_by_properties("field_properties")
        if not field_names:
            self.om.add_warning("No field input files.", "No fields will be simulated.", info_map)
        field_data: dict[str, dict[str, Any]] = {}
        for field_name in field_names:
            field_configuration_data: dict[str, Any] = self.im.get_data(field_name)
            field_data[field_name] = field_configuration_data
        return field_data

    def simulate(self) -> None:
        """Executes the simulation."""

        info_map = {
            "class": self.__class__.__name__,
            "function": self.simulate.__name__,
        }
        t_start_sim = timer.time()

        self._run_simulation_main_loop()

        self._post_simulation_processing()

        t_end_sim = timer.time()
        total_simulation_time = t_end_sim - t_start_sim

        self._post_simulation_reporting()

        self._post_simulation_logging(total_simulation_time, info_map)

    def _post_simulation_processing(self) -> None:
        """Runs end-of-simulation calculations for all active modules."""
        EEEManager.estimate_all(self.simulate_animals, self.simulate_feed, self.simulate_fields, self.simulate_manure)

    def _post_simulation_reporting(self) -> None:
        """Runs end-of-simulation reporting for all active modules."""
        if self.simulate_animals:
            AnimalModuleReporter.report_end_of_simulation(
                self.herd_manager.herd_statistics,
                self.herd_manager.herd_reproduction_statistics,
                self.time,
                self.herd_manager.heiferII_events_by_id,
                self.herd_manager.cow_events_by_id,
                self.herd_manager.animal_genetic_history_by_id,
            )

    def _post_simulation_logging(self, total_simulation_time: float, info_map: dict[str, str]) -> None:
        """Logs end-of-simulation warnings and timing for all active modules."""
        if self.simulate_manure:
            ManureExcretionCalculator.emit_dmi_below_min_summary(info_map)

        self.om.add_log("Simulation complete", "Simulation Completed.", info_map)
        total_simulation_time_log = f"Total simulation time is: {total_simulation_time}"
        self.om.add_log("total_simulation_time", total_simulation_time_log, info_map)

    def _run_simulation_main_loop(self) -> None:
        """
        The main loop for simulation.

        """
        for simulation_year in range(self.time.simulation_length_years):
            self._annual_simulation()

    def _execute_full_farm_daily_simulation(self) -> None:
        """
        Executes the daily simulation routines for a full farm with all sub-modules.

        Daily Full Farm Simulation Process:
        1. Field operations (manure applications, harvesting)
        2. Feed planning (recalculate feed availability, update purchase plans)
        3. Ration planning (periodic reformulation check, estimate future inventory, formulate ration,
        update purchase plans)
        4. Animal operations (feeding, growth, reproduction, and milk production routines)
        5. Manure operations (collect and process manure)
        6. Record keeping (time, weather, purchased feeds fed emissions)
        7. Advance simulation date

        """
        daily_harvested_crops = self._execute_daily_field_operations()

        self._receive_daily_harvested_crops(daily_harvested_crops)
        harvest_schedule = self._build_harvest_schedule(daily_harvested_crops)

        self._execute_feed_planning(harvest_schedule)

        self._execute_ration_planning()

        daily_manure_data, daily_purchased_feeds_fed = self._execute_daily_animal_operations()

        self._execute_daily_manure_operations(daily_manure_data)

        self._report_daily_records(daily_purchased_feeds_fed)

        self._advance_time()

    def _execute_field_only_simulation(self) -> None:
        """
        Executes the daily simulation routines for a field only modules.

        Daily Field Process:
        1. Field operations without sending the crops to the feed manager
        2. Record keeping (time, weather, purchased feeds fed emissions)
        3. Advance simulation date

        """
        self._execute_daily_field_operations()

        self._report_daily_records()

        self._advance_time()

    def _execute_field_and_feed_daily_simulation(self) -> None:
        """
        Executes the daily simulation routines for a farm with only the field and feed modules.

        Daily Field and Feed Simulation Process:
        1. Field operations (manure applications, harvesting)
        2. Feed planning (recalculate feed availability, update purchase plans)
        3. Ration planning (periodic reformulation check, estimate future inventory, formulate ration,
        update purchase plans)
        4. Record keeping (time, weather, purchased feeds fed emissions)
        5. Advance simulation date

        """
        daily_harvested_crops = self._execute_daily_field_operations()

        self._receive_daily_harvested_crops(daily_harvested_crops)
        harvest_schedule = self._build_harvest_schedule(daily_harvested_crops)

        self._execute_feed_planning(harvest_schedule)

        self._report_daily_records()

        self._advance_time()

    def _execute_animals_only_daily_simulation(self) -> None:
        """
        Executes the daily simulation routines for a farm with only animals.

        Daily Animals Only Simulation Process:
        1. Ration planning (periodic reformulation check, formulate ration)
        2. Animal operations (feeding, growth, reproduction, and milk production routines)
        3. Record keeping (time, weather, purchased feeds fed emissions)
        4. Advance simulation date

        """
        self._execute_ration_planning()

        _, daily_purchased_feeds_fed = self._execute_daily_animal_operations()

        self._report_daily_records(daily_purchased_feeds_fed)

        self._advance_time()

    def _execute_manure_only_daily_simulation(self) -> None:
        """
        Executes the daily simulation routines for a farm with only the manure module.

        Daily Manure Only Simulation Process:
        1. Manure operations (collect the user-defined daily manure streams and process manure)
        2. Record keeping (time, weather)
        3. Advance simulation date

        Notes
        -----
        There is no animal module to produce manure, so the manure that enters the manure system every day comes
        from the daily manure supply inputs instead.

        """
        daily_manure_data = self.daily_manure_supplier.get_daily_manure_streams()

        self._execute_daily_manure_operations(daily_manure_data)

        self._report_daily_records()

        self._advance_time()

    def _execute_feed_only_daily_simulation(self) -> None:
        """
        Executes the daily simulation routines for a farm with only the feed module.

        Daily Feed Only Simulation Process:
        1. Feed storage operations (report storage levels, process degradations)
        2. Record keeping (time, weather)
        3. Advance simulation date

        Notes
        -----
        The feed storages start the simulation holding the initial feed storage inventory given in the inputs, and no
        crops arrive after that: there is no crop and soil module to harvest any. Feed planning is not run either.
        Without animals there is no feed demand to plan against, so the ideal feeds to hold for the planning cycle are
        always empty and no feed is ever purchased. Nothing leaves storage other than through degradation.

        """
        self._execute_feed_storage_operations()

        self._report_daily_records()

        self._advance_time()

    def _execute_daily_field_operations(self) -> list[HarvestedCrop]:
        """Handles daily field operations including manure applications and crop harvesting/receiving."""
        manure_applications: list[ManureEventNutrientRequestResults] = self._generate_daily_manure_applications()
        harvested_crops: list[HarvestedCrop] = self.field_manager.daily_update_routine(
            self.weather, self.time, manure_applications
        )

        return harvested_crops

    def _generate_daily_manure_applications(self) -> list[ManureEventNutrientRequestResults]:
        """Requests nutrients from the manure manager for each field in the simulation.

        Returns
        -------
        list[ManureEventNutrientRequestResults]
            A list containing the ManureEvents and corresponding NutrientRequestResults to be applied to fields.
        """
        manure_applications: list[ManureEventNutrientRequestResults] = []
        for field in self.field_manager.fields:
            manure_events_requests = self.field_manager.check_manure_schedules(field, self.time)
            for manure_event_request in manure_events_requests:
                field_name = manure_event_request.field_name
                event = manure_event_request.event
                manure_request = manure_event_request.nutrient_request
                manure_request_results = None
                if manure_request is not None:
                    if self.simulate_manure:
                        manure_request_results = self.manure_manager.request_nutrients(
                            manure_request, field_name, self.time
                        )
                    else:
                        manure_request_results = FieldManureSupplier.request_nutrients(manure_request)
                manure_applications.append(ManureEventNutrientRequestResults(field_name, event, manure_request_results))
        return manure_applications

    def _receive_daily_harvested_crops(self, harvested_crops: list[HarvestedCrop]) -> None:
        """Receives and stores the crops harvested."""
        for crop in harvested_crops:
            self.feed_manager.receive_crop(crop, self.time.simulation_day)

        if self._should_recalculate_feed_planning:
            harvest_schedule_crops = set(crop.config_name for crop in harvested_crops)
            crops_to_get_next_harvest_dates = [
                crop for crop in self.feed_manager.crop_to_rufas_id.keys() if crop not in harvest_schedule_crops
            ]
            harvest_schedule_crops = harvest_schedule_crops.union(crops_to_get_next_harvest_dates)
            self.next_max_daily_feed_recalculation = self.time.current_date + self.max_daily_feed_recalculation_interval

    def _build_harvest_schedule(self, harvested_crops: list[HarvestedCrop]) -> dict[str, date | None]:
        """
        Builds a schedule of next harvest dates for all crop types.

        Parameters
        ----------
        harvested_crops : list[HarvestedCrop]
            A list of crops that were harvested on the current day.


        Returns
        -------
        dict[str, date | None]
            A dictionary mapping crops to their next harvest dates.
            If a crop does not have a scheduled next harvest, the value will be None.

        Notes
        -----
        - The method checks if it's time to recalculate feed planning, which is done at a user-specified interval.
        If it is time, it will include all crops that are relevant for feed planning in the harvest schedule,
        even if they were not harvested today.
        """
        harvest_schedule_crops = set(crop.config_name for crop in harvested_crops)
        harvest_schedule = self.field_manager.get_next_harvest_dates(list(harvest_schedule_crops))

        return harvest_schedule

    @property
    def _should_recalculate_feed_planning(self) -> bool:
        """Check if it's time to recalculate maximum daily feed allocations."""
        return self.next_max_daily_feed_recalculation == self.time.current_date

    def _execute_feed_planning(self, harvest_schedule: dict[str, date | None]) -> None:
        """
        Recalculates maximum daily feed allocations if it's time.

        Parameters
        ----------
        harvest_schedule : dict[str, date | None]
            A dictionary mapping crop config names to their next harvest dates, used to inform feed planning.
        """
        if harvest_schedule == {}:
            return

        total_projected_inventory = self.feed_manager.get_total_projected_inventory(
            self.time.current_date.date(), self.weather, self.time
        )
        next_harvest_dates_with_rufas_ids = self.feed_manager.translate_crop_config_name_to_rufas_id(harvest_schedule)

        ideal_feeds_to_purchase = (
            IdealFeeds({})
            if not self.simulate_animals
            else self._update_all_max_daily_feeds(total_projected_inventory, next_harvest_dates_with_rufas_ids)
        )
        self.feed_manager.manage_planning_cycle_purchases(ideal_feeds_to_purchase, self.time)

        self._execute_feed_storage_operations()

    def _execute_feed_storage_operations(self) -> None:
        """
        Reports the state of feed storage, and processes feed degradations if the degradation interval has elapsed.

        Notes
        -----
        This is the part of feed management that does not depend on anything outside the feed module, so a feed only
        simulation runs it on every simulated day rather than only on days that feed planning occurs.

        """
        self.feed_manager.report_feed_storage_levels(self.time.simulation_day, "daily_storage_levels")
        self.feed_manager.report_cumulative_purchased_feeds(self.time.simulation_day)

        if self._is_time_to_process_feed_degradations:
            self.next_degradations_processing = (self.time.current_date + self.feed_degradations_interval_length).date()
            self.feed_manager.process_degradations(self.weather, self.time)

    def _update_all_max_daily_feeds(
        self,
        total_projected_inventory: TotalInventory,
        next_harvest_dates_with_rufas_ids: dict[RUFAS_ID, date],
    ) -> IdealFeeds:
        """Wrapper function for HerdManager daily max feeds update."""
        return self.herd_manager.update_all_max_daily_feeds(
            total_projected_inventory, next_harvest_dates_with_rufas_ids, self.time
        )

    @property
    def _is_time_to_process_feed_degradations(self) -> bool:
        """Checks if it's time to process feed degradations"""
        return self.time.current_date.date() >= self.next_degradations_processing

    def _execute_ration_planning(self) -> None:
        """Checks if it's time to reformulate the ration and executes ration formulation if needed."""
        if self._is_time_to_reformulate_ration:
            self.next_ration_reformulation = (self.time.current_date + self.ration_formulation_interval_length).date()
            self._formulate_ration()
            self.herd_manager.update_herd_305_day_milk_yields()

    @property
    def _is_time_to_reformulate_ration(self) -> bool:
        """Checks if it's time to reformulate the ration based on the user-defined interval."""
        return self.time.current_date.date() >= self.next_ration_reformulation

    def _formulate_ration(self) -> None:
        """Formulates the ration for the animals."""
        current_temperature = self.weather.get_current_day_conditions(time=self.time).mean_air_temperature
        requested_feed = self.herd_manager.formulate_rations(
            self.available_feeds,
            current_temperature,
            self.ration_formulation_interval_length.days,
            self.time.simulation_day,
        )
        if self.simulate_feed:
            self.feed_manager.manage_ration_interval_purchases(requested_feed, self.time)
            self.feed_manager.report_feed_manager_balance(self.time.simulation_day)

        self.herd_manager.report_ration_interval_data(self.time.simulation_day)

    def _execute_daily_animal_operations(self) -> tuple[dict[str, ManureStream], dict[int, float]]:
        """
        Executes the daily animal routines.

        Returns
        -------
        tuple[dict[str, ManureStream] | None, dict[str, float]]
            - A dictionary mapping pens to their corresponding ManureStream objects generated
              from the daily routines. If animals are not being simulated, this will be None.
            - A dictionary mapping feed types to the amount of purchased feed fed to the herd.

        """
        all_manure_data = self.herd_manager.execute_daily_routines(
            self.available_feeds,
            self.time,
            self.weather,
        )

        requested_feed: RequestedFeed = self.herd_manager.collect_daily_feed_request()
        if self.simulate_feed:
            is_ok_to_feed_animals, daily_feeds_fed = self.feed_manager.manage_daily_feed_request(
                requested_feed,
                self.time,
            )
        else:
            is_ok_to_feed_animals = True
            daily_feeds_fed = FeedFulfillmentResults.fulfill_feed_request_as_purchased(requested_feed)

        daily_purchased_feeds_fed = daily_feeds_fed.purchased

        if not is_ok_to_feed_animals:
            info_map = {"class": self.__class__.__name__, "function": self._execute_daily_animal_operations.__name__}
            self.om.add_warning("Value: not enough feed for the herd", "Reformulating ration for all pens", info_map)
            self._formulate_ration()

        return all_manure_data, daily_purchased_feeds_fed

    def _execute_daily_manure_operations(self, daily_manure_data: dict[str, ManureStream] | None) -> None:
        """
        Executes the daily manure operations routine.

        Parameters
        ----------
        daily_manure_data : dict[str, ManureStream] | None
            A list of dictionaries containing manure data for each pen in the herd.
            If animals are not being simulated, this will be None.
        """
        if daily_manure_data is not None:
            self.manure_manager.run_daily_update(
                daily_manure_data, self.time, self.weather.get_current_day_conditions(self.time)
            )

    def _report_daily_records(self, daily_purchased_feeds_fed: dict[int, float] | None = None) -> None:
        """
        Reports the daily records for the simulation to OutputManager.

        Parameters
        ----------
        daily_purchased_feeds_fed : dict[int, float] | None
            A dictionary mapping feed types to the amount of purchased feed fed to the herd on the current day.
            If no purchased feed was fed, this will be None.
        """
        if daily_purchased_feeds_fed:
            self.emissions_estimator.calculate_purchased_feed_emissions(daily_purchased_feeds_fed)
        self.time.record_time()
        self.weather.record_weather(self.time)

    def _advance_time(self) -> None:
        """
        Advances time and increments simulation_day.
        """

        self.time.advance()

    def _run_post_annual_routines(self) -> None:
        """
        Writes the annual report to the output files
        Flushes the data in the output object
        Resets the state for the following year
        """

        self.annual_mass_balance(self.time)
        self.annual_reset()

    def _annual_simulation(self) -> None:
        """
        Executes the annual simulation routines.
        """
        for _ in range(self.time.year_start_day, self.time.year_end_day + 1):
            self._simulation_type_to_daily_simulation_function[self.simulation_type]()

        self._run_post_annual_routines()

    def annual_reset(self) -> None:
        """
        Resets all annual variables that require reset.
        """
        if self.simulate_fields:
            self.field_manager.annual_update_routine()

    def annual_mass_balance(self, time: RufasTime) -> None:
        pass
