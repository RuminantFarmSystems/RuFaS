import datetime
import math
from typing import Any

import numpy as np

from RUFAS.current_day_conditions import CurrentDayConditions
from RUFAS.output_manager import OutputManager
from RUFAS.rufas_time import RufasTime
from RUFAS.units import MeasurementUnits


class Weather:
    """
    The ``Weather`` class manages all weather data used to run a single simulation.

    Parameters
    ----------
    weather_file : dict[str, list[int | float]]
        The weather data file containing the weather data for the simulation.
    time : RufasTime
        The ``RufasTime`` instance containing time configuration information of the simulation.

    Attributes
    ----------
    weather_data : dict[datetime.datetime, CurrentDayConditions]
        A dictionary that maps a date to the corresponding ``CurrentDayConditions``.
    long_term_average_annual_temperature : float
        Mean of mean daily temperatures over all the weather data used by the simulation (°C).
    """

    def __init__(self, weather_file: dict[str, list[int | float]], time: RufasTime):
        """
        Initializes the ``Weather`` instance using user-supplied weather data and overall simulation parameters.

        Notes
        -----
        Contains daily weather information stored in 2D lists. Data lists are in the format ``Data[year][julian_day]``.
        Allows daily information to be accessed by indexing to ``[time.year - 1][time.day - 1]`` (list indexing starts
        at 0, time starts at 1).
        """
        self.om = OutputManager()
        self.weather_data: dict[datetime.datetime, Any] = {}
        self.air_temperature_override = None
        self.barn_temperature_override = None

        self.check_adequate_weather_data(weather_file, time)

        start_time = time.start_date
        end_time = time.end_date

        self.cos: list[float] = []
        self.sin: list[float] = []
        self.means: list[float] = []
        self.phase_shift: float = 0.0
        self.intercept_mean_temp: float = 0.0
        self.amplitude: float = 0.0

        for i in range(len(weather_file["year"])):
            year = int(weather_file["year"][i])
            jday = int(weather_file["jday"][i])
            date_key = RufasTime.convert_year_jday_to_date(year, jday)

            # Only include dates within the simulation period to save on space
            if start_time <= date_key <= end_time:
                self.cos.append(math.cos(2 * math.pi / 365 * jday))
                self.sin.append(math.sin(2 * math.pi / 365 * jday))
                self.means.append(weather_file["avg"][i])
                conditions = CurrentDayConditions(
                    incoming_light=weather_file["Hday"][i],
                    min_air_temperature=weather_file["low"][i],
                    mean_air_temperature=weather_file["avg"][i],
                    max_air_temperature=weather_file["high"][i],
                    precipitation=weather_file["precip"][i],
                    irrigation=weather_file["irrigation"][i],
                )
                if date_key in self.weather_data.keys():
                    info_map = {
                        "class": self.__class__.__name__,
                        "function": "__init__",
                        "prefix": "Weather",
                    }
                    self.om.add_warning(
                        "Duplicate weather warning", f"duplicate weather data found for the date {date_key}", info_map
                    )
                self.weather_data[date_key] = conditions

        self.long_term_average_annual_temperature = self._calculate_long_term_average_annual_temperature(
            weather_file["avg"]
        )

        self.set_linest_temperature_factors()

        info_map = {
            "class": self.__class__.__name__,
            "function": "__init__",
            "prefix": "Weather",
        }
        self.om.add_variable(
            "average_annual_temperature",
            self.long_term_average_annual_temperature,
            dict(info_map, **{"units": MeasurementUnits.DEGREES_CELSIUS}),
        )

    def set_linest_temperature_factors(self) -> None:
        """
        Fits a sinusoidal seasonal temperature model using least-squares regression.

        Notes
        -----
        This function performs least-squares regression using cosine and sine components to model seasonal air
        temperature. This enables determination of the amplitude and phase shift (peak) of the sinusoidal curve of
        seasonal air temperature. First, sin and cos coefficients are generated for each Julian day of the simulation.
        The function then fits the model:

        ``T(d) = A*cos(d) + B*sin(d) + C``

        where:
            - ``T(d)`` is the mean air temperature for day d in the simulation
            - ``A`` and ``B`` are coefficients
            - ``C`` is the intercept (mean)

        From the fitted model, the method calculates and stores the fitted intercept term representing average air
        temperature, amplitude of the modeled cos/sin function, and phase shift (peak temperature). These parameters are
        simulation-wide, i.e., only weather data utilized in the simulation is used. Days with missing (NaN) mean air
        temperatures are excluded from the regression.
        """
        mean_temperatures = np.array(self.means, dtype=float)
        cosine_components = np.array(self.cos, dtype=float)
        sine_components = np.array(self.sin, dtype=float)

        valid_days = ~np.isnan(mean_temperatures)
        mean_temperatures = mean_temperatures[valid_days]
        cosine_components = cosine_components[valid_days]
        sine_components = sine_components[valid_days]

        design_matrix = np.column_stack((cosine_components, sine_components, np.ones_like(mean_temperatures)))

        regression_coefficients, *_ = np.linalg.lstsq(design_matrix, mean_temperatures, rcond=None)

        cosine_coefficient, sine_coefficient, intercept_mean_temperature = regression_coefficients

        self.intercept_mean_temp = intercept_mean_temperature

        self.amplitude = math.sqrt(cosine_coefficient**2 + sine_coefficient**2)

        phase_angle_radians = math.atan2(sine_coefficient, cosine_coefficient)
        phase_shift_days = (phase_angle_radians / (2 * math.pi) * 365) + 365
        if phase_shift_days > 365:
            self.phase_shift = (phase_angle_radians / (2 * math.pi) * 365) - 365
        else:
            self.phase_shift = phase_shift_days

    def get_current_day_conditions(self, time: RufasTime, latitude: float | None = None) -> CurrentDayConditions:
        """
        Creates a ``CurrentDayConditions`` object containing all the weather conditions on the current day.

        Parameters
        ----------
        time: RufasTime
            ``RufasTime`` object containing the current time of the simulation.
        latitude : float | None, default None
            Latitude of the location which weather data is being collected for (degrees). If no latitude is provided,
            then the daylength will not be provided in the returned CurrentDayConditions instance.

        Returns
        -------
        CurrentDayConditions
            ``CurrentDayConditions`` instance including all the weather conditions of the specified date.

        Raises
        ------
        KeyError
            While attempting to collect weather conditions that are not contained in the ``Weather`` object.

        """
        if latitude:
            daylength = CurrentDayConditions.determine_daylength(
                time.current_julian_day, latitude, time.current_calendar_year
            )
        else:
            daylength = None
        try:
            self.weather_data[time.current_date].daylength = daylength
            self.weather_data[time.current_date].annual_mean_air_temperature = self.long_term_average_annual_temperature
        except KeyError:
            raise KeyError(
                f"Attempted to get weather conditions for day: {time.current_julian_day},"
                f" year: {time.current_calendar_year}."
            )
        current_day_conditions = self.weather_data[time.current_date]
        # if self.air_temperature_override is not None:
        #     current_day_conditions.mean_air_temperature = self.air_temperature_override
        #     current_day_conditions.max_air_temperature = self.air_temperature_override
        #     current_day_conditions.min_air_temperature = self.air_temperature_override
        return current_day_conditions
        # return self.weather_data[time.current_date]

    def get_conditions_series(
        self, time: RufasTime, starting_offset: int, ending_offset: int, latitude: float | None = None
    ) -> list[CurrentDayConditions]:
        """
        Generates a series of ``CurrentDayConditions``.

        Parameters
        ----------
        time : RufasTime
            A ``RufasTime`` instance containing the current time information of the simulation.
        starting_offset : int
            Number of days before or after the given date to start the weather conditions series.
        ending_offset : int
            Number of days before or after the given date to end the weather conditions series.
        latitude : float | None, default None
            The latitude of the location that weather conditions are being collected for (degrees). If no latitude is
            provided, then no daylengths will be included in weather conditions returned.

        Returns
        -------
        list[CurrentDayConditions]
            Series of ``CurrentDayConditions`` in chronological order.
        """
        conditions_list = []

        for i in range(starting_offset, ending_offset + 1):
            date = time.current_date + datetime.timedelta(days=i)
            if latitude:
                daylength = CurrentDayConditions.determine_daylength(int(date.strftime("%j")), latitude, date.year)
            else:
                daylength = None
            self.weather_data[date].daylength = daylength
            self.weather_data[date].annual_mean_air_temperature = self.long_term_average_annual_temperature
            conditions_list.append(self.weather_data[date])

        return conditions_list

    def record_weather(self, time: RufasTime) -> None:
        """
        Records the current weather conditions in the ``OutputManager``.

        Parameters
        ----------
        time: RufasTime
            ``RufasTime`` object containing the current time of the simulation.
        """
        info_map = {
            "class": self.__class__.__name__,
            "function": self.record_weather.__name__,
            "prefix": "Weather",
            "is_daily_variable": True,
        }
        current_weather = self.get_current_day_conditions(time)
        self.om.add_variable(
            "precipitation",
            current_weather.precipitation,
            dict(info_map, **{"units": MeasurementUnits.MILLIMETERS}),
        )
        self.om.add_variable(
            "rainfall", current_weather.rainfall, dict(info_map, **{"units": MeasurementUnits.MILLIMETERS})
        )
        self.om.add_variable(
            "snowfall", current_weather.snowfall, dict(info_map, **{"units": MeasurementUnits.MILLIMETERS})
        )
        self.om.add_variable(
            "maximum_temperature",
            current_weather.max_air_temperature,
            dict(info_map, **{"units": MeasurementUnits.DEGREES_CELSIUS}),
        )
        self.om.add_variable(
            "minimum_temperature",
            current_weather.min_air_temperature,
            dict(info_map, **{"units": MeasurementUnits.DEGREES_CELSIUS}),
        )
        self.om.add_variable(
            "average_temperature",
            current_weather.mean_air_temperature,
            dict(info_map, **{"units": MeasurementUnits.DEGREES_CELSIUS}),
        )
        self.om.add_variable(
            "radiation",
            current_weather.incoming_light,
            dict(info_map, **{"units": MeasurementUnits.MEGAJOULES_PER_SQUARE_METER}),
        )
        self.om.add_variable(
            "irrigation", current_weather.irrigation, dict(info_map, **{"units": MeasurementUnits.MILLIMETERS})
        )

    @staticmethod
    def _calculate_long_term_average_annual_temperature(
        daily_average_temperatures: list[float],
    ) -> float:
        """
        Calculates a long-term average annual air temperature from all daily average air temperatures in the simulation
        period.

        The result is a single representative annual temperature for the entire simulation rather than a separate
        average for each simulated year.

        Parameters
        ----------
        daily_average_temperatures : list[float]
            List of daily average air temperatures in the past to be run by the simulation (degrees C).

        Returns
        -------
        float
            The long-term average annual air temperature represented by the daily temperatures across the entire
            simulation period (degrees C).

        Raises
        ------
        ValueError
            If every daily average air temperature is missing.

        Notes
        -----
        This method calculates one representative annual air temperature by averaging
        all available daily average air temperatures across the simulation period.
        It does not calculate a separate value for each simulated year.

        Previous implementations recalculated the annual average for individual years,
        which caused the value to fluctuate more than desired. Using the full simulation
        period provides a more stable approximation of the location's typical annual
        air temperature.

        """
        daily_temperatures = np.array(daily_average_temperatures, dtype=float)
        missing_count = int(np.isnan(daily_temperatures).sum())
        info_map = {
            "class": Weather.__name__,
            "function": Weather._calculate_long_term_average_annual_temperature.__name__,
            "prefix": "Weather",
        }
        if missing_count == daily_temperatures.size:
            OutputManager().add_error(
                "No temperature data",
                "All daily average air temperatures in the weather data are missing, so the average annual air"
                " temperature cannot be calculated.",
                info_map,
            )
            raise ValueError("All daily average air temperatures in the weather data are missing")
        if missing_count > 0:
            OutputManager().add_warning(
                "Missing temperature data",
                f"{missing_count} daily average air temperature value(s) are missing from the weather data and are"
                " excluded from the average annual air temperature.",
                info_map,
            )
        return float(np.nanmean(daily_temperatures))

    @staticmethod
    def check_adequate_weather_data(weather_file: dict, time: RufasTime) -> None:
        """
        Checks that there is enough weather data to cover the whole simulation time.

        Parameters
        ----------
        weather_file: dict
            File containing weather data.
        time: RufasTime
            The ``RufasTime`` instance containing time configuration information of the simulation.

        Raises
        ------
        ValueError
            If there is not enough weather data to cover the simulation period.
        """
        om = OutputManager()
        years_list = weather_file["year"]
        days_list = weather_file["jday"]
        date_range = (time.end_date - time.start_date).days + 1

        for i in range(date_range):
            current_date = time.start_date + datetime.timedelta(days=i)
            current_date_year = current_date.year
            current_date_jday = current_date.timetuple().tm_yday

            if (current_date_jday in days_list) and (current_date_year in years_list):
                continue
            else:
                info_map = {
                    "class": "Weather",
                    "function": Weather.check_adequate_weather_data.__name__,
                }
                om.add_error(
                    "Inadequate weather data",
                    "Not enough weather data provided to support the duration of simulation period",
                    info_map,
                )
                raise ValueError("Not enough weather data provided to support the duration of simulation period")
