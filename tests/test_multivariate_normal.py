from collections.abc import Iterator

import numpy as np
import pytest
from pytest_mock import MockerFixture

from RUFAS.multivariate_normal import CovarianceMatrix, _covariance_transform, sample_multivariate_normal
from RUFAS.util import Utility


@pytest.fixture(autouse=True)
def isolate_sampling() -> Iterator[None]:
    state = np.random.get_state()
    _covariance_transform.cache_clear()
    try:
        yield
    finally:
        np.random.set_state(state)
        _covariance_transform.cache_clear()


@pytest.mark.parametrize("seed", [42, 123, 999])
@pytest.mark.parametrize("rho", [-1.0, -0.75, 0.0, 0.59, 1.0])
def test_bivariate_draws_preserve_numpy_sequence(seed: int, rho: float) -> None:
    x, y = np.sqrt(575.8), np.sqrt(281.4)
    covariance = [[x**2, rho * x * y], [rho * x * y, y**2]]
    np.random.seed(seed)
    reference = np.random.RandomState(seed)

    for means in [(0.0, 0.0), (-2.0, 40.0), (1.25, -3.5)]:
        expected = reference.multivariate_normal(means, covariance)
        actual = Utility.generate_bivariate_random_numbers(*means, x, y, rho)
        np.testing.assert_array_equal(actual, expected)
        assert np.random.normal() == reference.normal()


def test_transform_is_reused_only_for_matching_covariance(mocker: MockerFixture) -> None:
    svd = mocker.spy(np.linalg, "svd")
    covariance = ((2.0, 0.5), (0.5, 4.0))
    sample_multivariate_normal((0.0, 0.0), covariance)
    sample_multivariate_normal((4.0, 8.0), covariance)
    assert svd.call_count == 1
    sample_multivariate_normal((0.0, 0.0), ((2.0, -0.5), (-0.5, 4.0)))
    assert svd.call_count == 2
    assert not _covariance_transform(covariance).flags.writeable


def test_three_correlated_traits() -> None:
    means = (0.25, -1.5, 3.0)
    covariance = ((4.0, 0.5, -0.1), (0.5, 2.0, 0.3), (-0.1, 0.3, 1.0))
    np.random.seed(7)
    reference = np.random.RandomState(7)
    for _ in range(4):
        actual = sample_multivariate_normal(means, covariance)
        np.testing.assert_array_equal(actual, reference.multivariate_normal(means, covariance))


@pytest.mark.parametrize(
    "covariance",
    [
        ((1.0,),),
        ((1.0,), (0.0,)),
        ((1.0, 0.5), (0.0, 1.0)),
        ((1.0, 2.0), (2.0, 1.0)),
        ((1.0, 0.0), (0.0, np.nan)),
    ],
)
def test_invalid_covariance_does_not_consume_a_draw(covariance: CovarianceMatrix) -> None:
    np.random.seed(41)
    with pytest.raises(ValueError):
        sample_multivariate_normal((0.0, 0.0), covariance)
    assert np.random.normal() == np.random.RandomState(41).normal()


@pytest.mark.parametrize("x, y, rho", [(0.0, 1.0, 0.0), (1.0, -1.0, 0.0), (1.0, 1.0, 1.1), (1.0, 1.0, -1.1)])
def test_invalid_bivariate_parameters(x: float, y: float, rho: float) -> None:
    with pytest.raises(ValueError):
        Utility.generate_bivariate_random_numbers(0.0, 0.0, x, y, rho)
