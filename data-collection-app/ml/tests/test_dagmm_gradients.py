"""DAGMM を手で書いた逆伝播(解析勾配)が、数値微分(中央差分)と合うことを確かめる"""
import numpy as np
import pytest

from models.autoencoder.autoencoder import build_layer_sizes, init_network, parameter_arrays
from models.dagmm.dagmm import Dagmm, _init_estimator


def _small_model(feature_count: int, latent_dim: int, hidden_layers: int, n_components: int, seed: int) -> Dagmm:
    params = {"latent_dim": latent_dim, "hidden_layers": hidden_layers, "n_components": n_components,
              "estimation_hidden": 5, "lambda_energy": 0.1, "lambda_cov": 0.005, "seed": seed}
    model = Dagmm(params)
    rng = np.random.default_rng(seed)
    model.layer_sizes = build_layer_sizes(feature_count, latent_dim, hidden_layers)
    model.encoder = init_network(model.layer_sizes, rng)
    model.decoder = init_network(model.layer_sizes[::-1], rng)
    model.estimator = _init_estimator(model.layer_sizes[-1] + 3, 5, n_components, rng)
    for array in parameter_arrays(model.encoder) + parameter_arrays(model.decoder) + parameter_arrays(model.estimator):
        array += rng.normal(0, 0.2, array.shape)     # 偏りも 0 でなくして、全ての項が効くようにする
    return model


@pytest.mark.parametrize("feature_count,latent_dim,hidden_layers,n_components,seed",
                         [(5, 2, 1, 2, 0), (6, 3, 2, 3, 1), (3, 1, 1, 2, 2)])
def test_解析勾配は数値微分と一致する(feature_count, latent_dim, hidden_layers, n_components, seed):
    model = _small_model(feature_count, latent_dim, hidden_layers, n_components, seed)
    batch = np.random.default_rng(seed + 10).normal(size=(14, feature_count))
    _, analytic = model._loss_and_gradients(batch)
    parameters = parameter_arrays(model.encoder) + parameter_arrays(model.decoder) + parameter_arrays(model.estimator)

    step = 1e-6
    worst = 0.0
    for parameter, grad in zip(parameters, analytic):
        numeric = np.zeros_like(parameter)
        for index in np.ndindex(parameter.shape):
            original = parameter[index]
            parameter[index] = original + step
            upper = model._loss_and_gradients(batch)[0]
            parameter[index] = original - step
            lower = model._loss_and_gradients(batch)[0]
            parameter[index] = original
            numeric[index] = (upper - lower) / (2 * step)
        # 相対誤差(勾配が小さい場所では、絶対誤差に近くなる)
        relative = np.abs(numeric - grad) / (np.abs(numeric) + np.abs(grad) + 1e-6)
        worst = max(worst, relative.max())
    print(f"最大の相対誤差: {worst:.2e}")
    assert worst < 1e-5, f"解析勾配と数値微分がずれています(最大の相対誤差 {worst:.2e})"
