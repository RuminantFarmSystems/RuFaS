"""Sample correlated normal values using a reusable covariance transform."""

from functools import lru_cache

import numpy as np
from numpy.typing import NDArray


CovarianceMatrix = tuple[tuple[float, ...], ...]


@lru_cache(maxsize=16)
def _covariance_transform(covariance: CovarianceMatrix) -> NDArray[np.float64]:
    """Factor a covariance matrix using the same SVD convention as NumPy's RandomState."""
    matrix = np.asarray(covariance, dtype=np.float64)
    if matrix.shape != (len(covariance), len(covariance)) or not np.isfinite(matrix).all():
        raise ValueError("The covariance matrix must be square and finite.")

    _, singular_values, right_vectors = np.linalg.svd(matrix)
    if not np.allclose((right_vectors.T * singular_values) @ right_vectors, matrix, rtol=1e-8, atol=1e-8):
        raise ValueError("The covariance matrix must be symmetric and positive semidefinite.")

    transform: NDArray[np.float64] = np.sqrt(singular_values)[:, None] * right_vectors
    transform.flags.writeable = False
    return transform


def sample_multivariate_normal(means: tuple[float, ...], covariance: CovarianceMatrix) -> NDArray[np.float64]:
    """Draw one sample in the same order as np.random.multivariate_normal."""
    if not means or len(means) != len(covariance):
        raise ValueError("Provide one mean per row of a nonempty covariance matrix.")
    transform = _covariance_transform(covariance)
    noise = np.random.standard_normal((1, len(means)))
    sample: NDArray[np.float64] = noise.dot(transform)[0] + means
    return sample
