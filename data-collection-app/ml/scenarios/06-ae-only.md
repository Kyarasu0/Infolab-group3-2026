# 06-ae-only
AE だけで、通常か異常かを判定する(疲労・ストレスの種類は当てない)。寿司打の記録(疲労・ストレスが両方1が通常、それ以外が異常)で、通常の窓だけを学習する

- 乖離ゲート: あり

## データ
- データセット: sushida-version1/ml_sushida.db
- 高いとみなす点: 2
- 特徴量: speed, speed_cv, strength_median_g, strength_cv, strength_top10_g, interrupt_rate_per_min, activity_ratio, centroid_median_hz

## 評価
- 計画: kfold-5

## パイプライン
1. AutoEncoder(latent_dim = 2, hidden_layers = 2)[input | features: normal_features, labels: null][output | latent, decoded, residual, anomaly_score]
