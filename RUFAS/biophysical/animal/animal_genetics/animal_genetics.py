import numpy as np

from RUFAS.output_manager import OutputManager
from RUFAS.units import MeasurementUnits

from RUFAS.biophysical.animal.animal_config import AnimalConfig
from RUFAS.biophysical.animal.data_types.animal_types import AnimalType
from RUFAS.util import Utility

FAT_RELIABILITY_BY_PARITY = {0: 0.75, 1: 0.80, 2: 0.85, 3: 0.90}
PROTEIN_RELIABILITY_BY_PARITY = {0: 0.75, 1: 0.80, 2: 0.85, 3: 0.90}

UNITS = {
    "TBV_fat": MeasurementUnits.KILOGRAMS,
    "TBV_protein": MeasurementUnits.KILOGRAMS,
    "E_permanent_fat": MeasurementUnits.KILOGRAMS,
    "E_permanent_protein": MeasurementUnits.KILOGRAMS,
    "E_temporary_fat": MeasurementUnits.KILOGRAMS,
    "E_temporary_protein": MeasurementUnits.KILOGRAMS,
    "phenotype_fat": MeasurementUnits.KILOGRAMS,
    "phenotype_protein": MeasurementUnits.KILOGRAMS,
    "EBV_fat": MeasurementUnits.KILOGRAMS,
    "EBV_protein": MeasurementUnits.KILOGRAMS,
    "ranking_index": MeasurementUnits.UNITLESS,
}


class Genetics:
    """
    Genetic attributes of an animal.

    The variances and correlations of the true breeding value, permanent environmental effect, and temporary
    environmental effect distributions are read from ``AnimalConfig``, where they are user inputs in the
    ``genetics`` section of the animal input that default to the CDCB national averages.

    Animals without a simulated dam (the initial herd and purchased replacements) draw their true breeding values
    around the national average breeding value of their birth year, which is also read from ``AnimalConfig``.

    Attributes
    ----------
    TBV_fat : float
        True Breeding Value for fat, (kg).
    TBV_protein : float
        True Breeding Value for protein, (kg).
    E_permanent_fat : float
        Permanent Environment Effect for fat, (kg).
    E_permanent_protein : float
        Permanent Environment Effect for protein, (kg).
    E_temporary_fat : float
        Temporary Environment Effect for fat, (kg).
    E_temporary_protein : float
        Temporary Environment Effect for protein, (kg).
    phenotype_fat : float
        Phenotype for fat, (kg).
    phenotype_protein : float
        Phenotype for protein, (kg).
    EBV_fat : float
        Estimated Breeding Value for fat, (kg).
    EBV_protein : float
        Estimated Breeding Value for protein, (kg).
    ranking_index : float
        Ranking index for animal performance.
    top_semen_too_early_warning : bool
        A flag indicating if a warning for animals born before the earliest available top semen data was raised.
    top_semen_too_recent_warning : bool
        A flag indicating if a warning for animals born after the latest available top semen data was raised.
    phenotype_too_early_warning : bool
        A flag indicating if a warning for animals born before the earliest available phenotype data was raised.
    phenotype_too_recent_warning : bool
        A flag indicating if a warning for animals born before the latest available phenotype data was raised.
    national_average_too_early_warning : bool
        A flag indicating if a warning for animals born before the earliest available national average breeding
        value data was raised.
    national_average_too_recent_warning : bool
        A flag indicating if a warning for animals born after the latest available national average breeding
        value data was raised.
    om : OutputManager
        An instance of the OutputManager class.
    """

    TBV_fat: float
    TBV_protein: float
    E_permanent_fat: float
    E_permanent_protein: float

    E_temporary_fat: float
    E_temporary_protein: float
    phenotype_fat: float
    phenotype_protein: float
    EBV_fat: float
    EBV_protein: float
    ranking_index: float

    top_semen_too_early_warning: bool = False
    top_semen_too_recent_warning: bool = False
    phenotype_too_early_warning: bool = False
    phenotype_too_recent_warning: bool = False
    national_average_too_early_warning: bool = False
    national_average_too_recent_warning: bool = False

    om = OutputManager()

    def __init__(
        self,
        birth_year: int,
        animal_type: AnimalType,
        *,
        initialize_new_born_calf: bool = False,
        dam_tbv_fat: float | None = None,
        dam_tbv_protein: float | None = None,
        birth_month: int | None = None,
    ) -> None:
        """Initialize genetic attributes."""
        if initialize_new_born_calf:
            if animal_type != AnimalType.CALF or dam_tbv_fat is None or dam_tbv_protein is None or birth_month is None:
                error_message = (
                    "Initializing genetics for a newborn calf needs the calf animal type, the dam's true breeding "
                    f"values for fat and protein, and the birth month, received {animal_type=}, {dam_tbv_fat=}, "
                    f"{dam_tbv_protein=}, and {birth_month=}. Provide all of these values, or set "
                    "initialize_new_born_calf to False to draw the true breeding values from the herd-level "
                    "distribution."
                )
                self.om.add_error(
                    "Invalid newborn calf genetics initialization",
                    error_message,
                    info_map={"class": self.__class__.__name__, "function": "__init__"},
                )
                raise ValueError(error_message)
            self.TBV_fat, self.TBV_protein = self._calculate_newborn_calf_tbv_values(
                dam_tbv_fat, dam_tbv_protein, f"{birth_year}-{birth_month:02d}"
            )
        else:
            self.TBV_fat, self.TBV_protein = self._calculate_tbv_values(birth_year=birth_year)
        self.E_permanent_fat, self.E_permanent_protein = self._calculate_ep_values()
        self.E_temporary_fat, self.E_temporary_protein = self._calculate_et_values()
        self.phenotype_fat, self.phenotype_protein = self._calculate_phenotype_values(birth_year=birth_year)
        self.EBV_fat, self.EBV_protein = 0.0, 0.0
        self.ranking_index = 0.0

    def calculate_ebv_and_ranking_index(
        self,
        animal_type: AnimalType,
        group_specific_TBV_fat_mean: float,
        group_specific_TBV_protein_mean: float,
        parity: int | None,
    ) -> None:
        """Calculate EBV and ranking index values."""
        self.EBV_fat, self.EBV_protein = self._calculate_ebv_values(
            animal_type=animal_type,
            group_specific_TBV_fat_mean=group_specific_TBV_fat_mean,
            group_specific_TBV_protein_mean=group_specific_TBV_protein_mean,
            parity=parity,
        )
        self.ranking_index = self._calculate_ranking_index()

    def recalculate_values_at_lactation_start(
        self,
        birth_year: int,
        animal_type: AnimalType,
        parity: int,
        group_specific_TBV_fat_mean: float,
        group_specific_TBV_protein_mean: float,
    ) -> None:
        """Recalculate genetic values at lactation start."""
        self.E_temporary_fat, self.E_temporary_protein = self._calculate_et_values()
        self.phenotype_fat, self.phenotype_protein = self._calculate_phenotype_values(birth_year=birth_year)
        if parity <= 3:
            self.EBV_fat, self.EBV_protein = self._calculate_ebv_values(
                animal_type=animal_type,
                parity=parity,
                group_specific_TBV_fat_mean=group_specific_TBV_fat_mean,
                group_specific_TBV_protein_mean=group_specific_TBV_protein_mean,
            )
        self.ranking_index = self._calculate_ranking_index()

    def _calculate_tbv_values(self, birth_year: int) -> tuple[float, float]:
        """
        Calculate TBV values for an animal entering the herd without a simulated dam.

        Parameters
        ----------
        birth_year : int
            The birth year of the animal.

        Returns
        -------
        tuple[float, float]
            - TBV for fat, (kg).
            - TBV for protein, (kg).

        Notes
        -----
        The TBV distribution is centered on the national average breeding values of animals born in the same year
        and uses the herd-level TBV variances and correlation.

        """
        national_average_fat, national_average_protein = Genetics.get_national_average_breeding_values(birth_year)
        tbv_fat, tbv_protein = Utility.generate_bivariate_random_numbers(
            national_average_fat,
            national_average_protein,
            np.sqrt(AnimalConfig.tbv_fat_variance),
            np.sqrt(AnimalConfig.tbv_protein_variance),
            AnimalConfig.tbv_correlation,
        )
        return tbv_fat, tbv_protein

    @classmethod
    def get_national_average_breeding_values(cls, birth_year: int) -> tuple[float, float]:
        """
        Gets the national average breeding values (BV) for fat and protein of animals born in the given year.

        Parameters
        ----------
        birth_year : int
            The birth year of the animal.

        Returns
        -------
        tuple[float, float]
            - National average BV for fat, (kg).
            - National average BV for protein, (kg).

        Raises
        ------
        KeyError
            If the birth year is within the range of the available data but has no entry.

        Notes
        -----
        Animals born before the earliest or after the latest available birth year use the values of the nearest
        available year. A warning is logged the first time each of these two cases occurs.

        """
        try:
            national_average_fat = AnimalConfig.national_average_breeding_value["fat_kg"][birth_year]
            national_average_protein = AnimalConfig.national_average_breeding_value["protein_kg"][birth_year]
        except KeyError as key_error:
            info_map = {
                "class": cls.__name__,
                "function": cls.get_national_average_breeding_values.__name__,
            }
            earliest_birth_year = min(AnimalConfig.national_average_breeding_value["fat_kg"])
            latest_birth_year = max(AnimalConfig.national_average_breeding_value["fat_kg"])
            if birth_year < earliest_birth_year:
                national_average_fat = AnimalConfig.national_average_breeding_value["fat_kg"][earliest_birth_year]
                national_average_protein = AnimalConfig.national_average_breeding_value["protein_kg"][
                    earliest_birth_year
                ]
                if not cls.national_average_too_early_warning:
                    cls.om.add_warning(
                        "Animal born before the earliest available National Average Breeding Value data",
                        f"All animals born before {earliest_birth_year} will use values {national_average_fat=} "
                        f"and {national_average_protein=} from the earliest available year of "
                        f"{earliest_birth_year}.",
                        info_map,
                    )
                    cls.set_national_average_too_early_warning_raised(True)
            elif birth_year > latest_birth_year:
                national_average_fat = AnimalConfig.national_average_breeding_value["fat_kg"][latest_birth_year]
                national_average_protein = AnimalConfig.national_average_breeding_value["protein_kg"][latest_birth_year]
                if not cls.national_average_too_recent_warning:
                    cls.om.add_warning(
                        "Animal born after the latest available National Average Breeding Value data",
                        f"All animals born after {latest_birth_year} will use values {national_average_fat=} "
                        f"and {national_average_protein=} from the latest available year of {latest_birth_year}.",
                        info_map,
                    )
                    cls.set_national_average_too_recent_warning_raised(True)
            else:
                cls.om.add_error("National average breeding value key error.", str(key_error), info_map)
                raise key_error
        return national_average_fat, national_average_protein

    def _calculate_newborn_calf_tbv_values(
        self, dam_tbv_fat: float, dam_tbv_protein: float, birth_year_month: str
    ) -> tuple[float, float]:
        """Calculate TBV values for a newborn calf."""
        try:
            tbv_fat_top_semen = AnimalConfig.top_listing_semen["estimated_fat"][birth_year_month]
            tbv_protein_top_semen = AnimalConfig.top_listing_semen["estimated_protein"][birth_year_month]
        except KeyError as key_error:
            info_map = {
                "class": self.__class__.__name__,
                "function": self._calculate_newborn_calf_tbv_values.__name__,
            }
            earliest_top_semen_date = min(AnimalConfig.top_listing_semen["estimated_fat"])
            latest_top_semen_date = max(AnimalConfig.top_listing_semen["estimated_fat"])
            if birth_year_month < earliest_top_semen_date:
                tbv_fat_top_semen = AnimalConfig.top_listing_semen["estimated_fat"][earliest_top_semen_date]
                tbv_protein_top_semen = AnimalConfig.top_listing_semen["estimated_protein"][earliest_top_semen_date]
                if not Genetics.top_semen_too_early_warning:
                    self.om.add_warning(
                        "Animal born before the earliest available Top Listing Semen data",
                        f"All animals born before {earliest_top_semen_date} will have use values "
                        f"{tbv_fat_top_semen=} and {tbv_protein_top_semen=} "
                        f"from the earliest available date of {earliest_top_semen_date}.",
                        info_map,
                    )
                    Genetics.set_top_semen_too_early_warning_raised(True)
            elif birth_year_month > latest_top_semen_date:
                tbv_fat_top_semen = AnimalConfig.top_listing_semen["estimated_fat"][latest_top_semen_date]
                tbv_protein_top_semen = AnimalConfig.top_listing_semen["estimated_protein"][latest_top_semen_date]
                if not Genetics.top_semen_too_recent_warning:
                    self.om.add_warning(
                        "Animal born after the latest available Top Listing Semen data",
                        f"All animals born after {latest_top_semen_date} will have use values "
                        f"{tbv_fat_top_semen=} and {tbv_protein_top_semen=} "
                        f"from the earliest available date of {earliest_top_semen_date}.",
                        info_map,
                    )
                    Genetics.set_birthdate_too_recent_warning_raised(True)

            else:
                self.om.add_error("Newborn calf tbv calculation key error.", str(key_error), info_map)
                raise key_error
        mean_tbv_fat = (tbv_fat_top_semen + dam_tbv_fat) / 2
        mean_tbv_protein = (tbv_protein_top_semen + dam_tbv_protein) / 2

        std_tbv_fat = np.sqrt(AnimalConfig.tbv_fat_variance / 2)
        std_tbv_protein = np.sqrt(AnimalConfig.tbv_protein_variance / 2)

        tbv_fat, tbv_protein = Utility.generate_bivariate_random_numbers(
            mean_tbv_fat, mean_tbv_protein, std_tbv_fat, std_tbv_protein, AnimalConfig.tbv_correlation
        )

        return tbv_fat, tbv_protein

    def _calculate_ep_values(self) -> tuple[float, float]:
        """Calculate Permanent Environment Effect (E_permanent) values using the herd-level distribution."""
        ep_fat, ep_protein = Utility.generate_bivariate_random_numbers(
            0.0,
            0.0,
            np.sqrt(AnimalConfig.permanent_environment_fat_variance),
            np.sqrt(AnimalConfig.permanent_environment_protein_variance),
            AnimalConfig.permanent_environment_correlation,
        )
        return ep_fat, ep_protein

    def _calculate_et_values(self) -> tuple[float, float]:
        """Calculate Temporary Environment Effect (E_temporary) values using the herd-level distribution."""
        et_fat, et_protein = Utility.generate_bivariate_random_numbers(
            0.0,
            0.0,
            np.sqrt(AnimalConfig.temporary_environment_fat_variance),
            np.sqrt(AnimalConfig.temporary_environment_protein_variance),
            AnimalConfig.temporary_environment_correlation,
        )
        return et_fat, et_protein

    def _calculate_phenotype_values(self, birth_year: int) -> tuple[float, float]:
        """
        Calculate phenotype values.

        Parameters
        ----------
        birth_year : int
            The birth year of the animal.

        Returns
        -------
        tuple[float, float]
            - Phenotype for fat, (kg).
            - Phenotype for protein, (kg).

        Notes
        -----
        The phenotype is the mean phenotype of animals born in the same year, plus the deviation of the animal's
        TBV from the national average breeding value of that birth year, plus the permanent and temporary
        environmental effects.

        """
        try:
            mean_fat = AnimalConfig.average_phenotype["fat_kg"][birth_year]
            mean_protein = AnimalConfig.average_phenotype["protein_kg"][birth_year]
        except KeyError as key_error:
            info_map = {
                "class": self.__class__.__name__,
                "function": self._calculate_phenotype_values.__name__,
            }
            earliest_phenotype_date = min(AnimalConfig.average_phenotype["fat_kg"])
            latest_phenotype_date = max(AnimalConfig.average_phenotype["fat_kg"])
            if birth_year < earliest_phenotype_date:
                mean_fat = AnimalConfig.average_phenotype["fat_kg"][earliest_phenotype_date]
                mean_protein = AnimalConfig.average_phenotype["protein_kg"][earliest_phenotype_date]
                if not Genetics.phenotype_too_early_warning:
                    self.om.add_warning(
                        "Animal born before the earliest available Average Phenotype data",
                        f"All animals born before {earliest_phenotype_date} will have use values {mean_fat=} and "
                        f"{mean_protein=} from the earliest available year of {earliest_phenotype_date}.",
                        info_map,
                    )
                    Genetics.set_phenotype_too_early_warning_raised(True)
            elif birth_year > latest_phenotype_date:
                mean_fat = AnimalConfig.average_phenotype["fat_kg"][latest_phenotype_date]
                mean_protein = AnimalConfig.average_phenotype["protein_kg"][latest_phenotype_date]
                if not Genetics.phenotype_too_recent_warning:
                    self.om.add_warning(
                        "Animal born after the latest available Average Phenotype data",
                        f"All animals born after {latest_phenotype_date} will have use values "
                        f"{mean_fat=} and {mean_protein=} "
                        f"from the earliest available date of {latest_phenotype_date}.",
                        info_map,
                    )
                    Genetics.set_phenotype_too_recent_warning_raised(True)

            else:
                self.om.add_error("Phenotype value calculation key error.", str(key_error), info_map)
                raise key_error
        national_average_fat, national_average_protein = Genetics.get_national_average_breeding_values(birth_year)
        phenotype_fat = mean_fat + (self.TBV_fat - national_average_fat) + self.E_permanent_fat + self.E_temporary_fat
        phenotype_protein = (
            mean_protein
            + (self.TBV_protein - national_average_protein)
            + self.E_permanent_protein
            + self.E_temporary_protein
        )
        return phenotype_fat, phenotype_protein

    def _calculate_ebv_values(
        self,
        animal_type: AnimalType,
        group_specific_TBV_fat_mean: float,
        group_specific_TBV_protein_mean: float,
        parity: int | None,
    ) -> tuple[float, float]:
        """
        Calculates estimated breeding values (EBV) for fat and protein.

        Mean EBV for each trait is derived from the group mean TBV and the animal's
        own TBV, weighted by the reliability for the given parity. Gaussian
        noise scaled by the EBV standard deviation is added to reflect estimation
        uncertainty.

        Parameters
        ----------
        animal_type : AnimalType
            Type of the animal, used to determine whether parity-based reliability
            lookup applies.
        group_specific_TBV_fat_mean : float
            Mean true breeding value for fat across the animal's group.
        group_specific_TBV_protein_mean : float
            Mean true breeding value for protein across the animal's group.
        parity : int or None
            Parity of the animal. Used to select reliability values for cows.
            Ignored for non-cow animal types.

        Returns
        -------
        tuple[float, float]
            - EBV for fat.
            - EBV for protein.

        """
        parity_index = min(parity, 3) if animal_type.is_cow and parity is not None else 0
        fat_reliability = FAT_RELIABILITY_BY_PARITY[parity_index]
        protein_reliability = PROTEIN_RELIABILITY_BY_PARITY[parity_index]

        mean_ebv_fat = group_specific_TBV_fat_mean + (self.TBV_fat - group_specific_TBV_fat_mean) * fat_reliability
        mean_ebv_protein = (
            group_specific_TBV_protein_mean + (self.TBV_protein - group_specific_TBV_protein_mean) * protein_reliability
        )

        std_ebv_fat = np.sqrt((1 - fat_reliability) * fat_reliability * AnimalConfig.tbv_fat_variance)
        std_ebv_protein = np.sqrt((1 - protein_reliability) * protein_reliability * AnimalConfig.tbv_protein_variance)

        noise_ebv_fat = np.random.normal(0.0, std_ebv_fat)
        noise_ebv_protein = np.random.normal(0.0, std_ebv_protein)

        ebv_fat = mean_ebv_fat + noise_ebv_fat
        ebv_protein = mean_ebv_protein + noise_ebv_protein
        return ebv_fat, ebv_protein

    def _calculate_ranking_index(self) -> float:
        """Calculate ranking index."""
        user_defined_weights: dict[str, float] = AnimalConfig.genetic_selection_index_weights
        if user_defined_weights and user_defined_weights["fat"] >= 0 and user_defined_weights["protein"] >= 0:
            return user_defined_weights["fat"] * self.EBV_fat + user_defined_weights["protein"] * self.EBV_protein
        return 0.318 * self.EBV_fat + 0.13 * self.EBV_protein

    @staticmethod
    def calculate_average_genetic_values(list_of_genetics: list["Genetics"]) -> dict[str, float | None]:
        """Calculate average genetic values for a list of genetics."""
        if (num_animal := len(list_of_genetics)) <= 0:
            return {
                "TBV_fat": None,
                "TBV_protein": None,
                "E_permanent_fat": None,
                "E_permanent_protein": None,
                "E_temporary_fat": None,
                "E_temporary_protein": None,
                "phenotype_fat": None,
                "phenotype_protein": None,
                "EBV_fat": None,
                "EBV_protein": None,
                "ranking_index": None,
            }
        else:
            return {
                "TBV_fat": sum([genetic.TBV_fat for genetic in list_of_genetics]) / num_animal,
                "TBV_protein": sum([genetic.TBV_protein for genetic in list_of_genetics]) / num_animal,
                "E_permanent_fat": sum([genetic.E_permanent_fat for genetic in list_of_genetics]) / num_animal,
                "E_permanent_protein": sum([genetic.E_permanent_protein for genetic in list_of_genetics]) / num_animal,
                "E_temporary_fat": sum([genetic.E_temporary_fat for genetic in list_of_genetics]) / num_animal,
                "E_temporary_protein": sum([genetic.E_temporary_protein for genetic in list_of_genetics]) / num_animal,
                "phenotype_fat": sum([genetic.phenotype_fat for genetic in list_of_genetics]) / num_animal,
                "phenotype_protein": sum([genetic.phenotype_protein for genetic in list_of_genetics]) / num_animal,
                "EBV_fat": sum([genetic.EBV_fat for genetic in list_of_genetics]) / num_animal,
                "EBV_protein": sum([genetic.EBV_protein for genetic in list_of_genetics]) / num_animal,
                "ranking_index": sum([genetic.ranking_index for genetic in list_of_genetics]) / num_animal,
            }

    @staticmethod
    def calculate_average_tbv(list_of_genetics: list["Genetics"]) -> tuple[float, float]:
        """Calculate average TBV values for a specific group of animals."""
        num_animals = len(list_of_genetics)
        return (
            sum([genetic.TBV_fat for genetic in list_of_genetics]) / num_animals if num_animals > 0 else 0.0,
            sum([genetic.TBV_protein for genetic in list_of_genetics]) / num_animals if num_animals > 0 else 0.0,
        )

    @property
    def dict_representation(self) -> dict[str, float]:
        """Return dictionary representation of the genetics properties of the animal."""
        return {
            "TBV_fat": self.TBV_fat,
            "TBV_protein": self.TBV_protein,
            "E_permanent_fat": self.E_permanent_fat,
            "E_permanent_protein": self.E_permanent_protein,
            "E_temporary_fat": self.E_temporary_fat,
            "E_temporary_protein": self.E_temporary_protein,
            "phenotype_fat": self.phenotype_fat,
            "phenotype_protein": self.phenotype_protein,
            "EBV_fat": self.EBV_fat,
            "EBV_protein": self.EBV_protein,
            "ranking_index": self.ranking_index,
        }

    @classmethod
    def set_top_semen_too_early_warning_raised(cls, birthdate_too_early_warning_raised: bool) -> None:
        """
        Sets the flag indicating whether a warning has been raised for animals born before
        the earliest available top semen listing data.

        Parameters
        ----------
        birthdate_too_early_warning_raised : bool
            True if the birthdate too early warning for top semen has been raised, False otherwise.
        """
        cls.top_semen_too_early_warning = birthdate_too_early_warning_raised

    @classmethod
    def set_birthdate_too_recent_warning_raised(cls, birthdate_too_recent_warning_raised: bool) -> None:
        """
        Sets the flag indicating whether a warning has been raised for animals born after
        the latest available top semen listing data.

        Parameters
        ----------
        birthdate_too_recent_warning_raised : bool
            True if the birthdate too recent warning for top semen has been raised, False otherwise.
        """
        cls.top_semen_too_recent_warning = birthdate_too_recent_warning_raised

    @classmethod
    def set_phenotype_too_early_warning_raised(cls, birthdate_too_early_warning_raised: bool) -> None:
        """
        Sets the flag indicating whether a warning has been raised for animals born before
        the earliest available average phenotype data.

        Parameters
        ----------
        birthdate_too_early_warning_raised : bool
            True if the birthdate too early warning for phenotype has been raised, False otherwise.
        """
        cls.phenotype_too_early_warning = birthdate_too_early_warning_raised

    @classmethod
    def set_phenotype_too_recent_warning_raised(cls, birthdate_too_recent_warning_raised: bool) -> None:
        """
        Sets the flag indicating whether a warning has been raised for animals born after
        the latest available average phenotype data.

        Parameters
        ----------
        birthdate_too_recent_warning_raised : bool
            True if the birthdate too recent warning for phenotype has been raised, False otherwise.
        """
        cls.phenotype_too_recent_warning = birthdate_too_recent_warning_raised

    @classmethod
    def set_national_average_too_early_warning_raised(cls, birthdate_too_early_warning_raised: bool) -> None:
        """
        Sets the flag indicating whether a warning has been raised for animals born before
        the earliest available national average breeding value data.

        Parameters
        ----------
        birthdate_too_early_warning_raised : bool
            True if the birthdate too early warning for the national average breeding value has been raised,
            False otherwise.
        """
        cls.national_average_too_early_warning = birthdate_too_early_warning_raised

    @classmethod
    def set_national_average_too_recent_warning_raised(cls, birthdate_too_recent_warning_raised: bool) -> None:
        """
        Sets the flag indicating whether a warning has been raised for animals born after
        the latest available national average breeding value data.

        Parameters
        ----------
        birthdate_too_recent_warning_raised : bool
            True if the birthdate too recent warning for the national average breeding value has been raised,
            False otherwise.
        """
        cls.national_average_too_recent_warning = birthdate_too_recent_warning_raised
