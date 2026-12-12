"""AE の逆伝播(手で書いた連鎖律)が正しいか、数値微分と比べて確かめる"""
import numpy as np

from models.autoencoder.autoencoder import Adam, backward, forward, init_network


def _loss(encoder, decoder, x) -> float:
    latent, _ = forward(encoder, x)
    restored, _ = forward(decoder, latent)
    return float(np.mean((restored - x) ** 2))


def test_逆伝播の勾配は_数値微分と一致する():
    rng = np.random.default_rng(1)
    sizes = [6, 4, 3]
    encoder, decoder = init_network(sizes, rng), init_network(sizes[::-1], rng)
    for layer in encoder + decoder:                       # 偏りも勾配に効くように、0以外にしておく
        layer["bias"] += rng.normal(0, 0.3, layer["bias"].shape)
    x = rng.normal(size=(5, 6))

    # 1. 解析的な勾配(backward)
    latent, encoder_cache = forward(encoder, x)
    restored, decoder_cache = forward(decoder, latent)
    decoder_grads, grad_latent = backward(decoder, decoder_cache, 2 * (restored - x) / x.size)
    encoder_grads, _ = backward(encoder, encoder_cache, grad_latent)

    # 2. 数値微分(中央差分)と、全ての重み・偏りで比べる
    for layers, grads in ((encoder, encoder_grads), (decoder, decoder_grads)):
        for layer, grad in zip(layers, grads):
            for name in ("weight", "bias"):
                array = layer[name]
                for index in np.ndindex(array.shape):
                    original = array[index]
                    array[index] = original + 1e-6
                    upper = _loss(encoder, decoder, x)
                    array[index] = original - 1e-6
                    lower = _loss(encoder, decoder, x)
                    array[index] = original
                    assert abs((upper - lower) / 2e-6 - grad[name][index]) < 1e-6


def test_Adamは勾配の向きと逆に_重みを動かす():
    weight = np.array([1.0, -1.0])
    Adam([weight], learning_rate=0.1).step([np.array([1.0, -1.0])])
    assert weight[0] < 1.0 and weight[1] > -1.0
