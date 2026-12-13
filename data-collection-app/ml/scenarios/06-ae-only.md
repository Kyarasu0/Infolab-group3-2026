# 06-ae-only
AE だけで、通常か異常かを判定する(疲労・ストレスの種類は当てない)。寿司打の記録(疲労もストレスも1・2が通常、どちらかが4・5が異常、3は使わない)で、通常の窓だけを学習する

- 乖離ゲート: あり

## データ
- データセット: sushida-version1/ml_sushida.db
- 高いとみなす点: 4
- 特徴量: speed, speed_cv, strength_median_g, strength_cv, strength_top10_g, interrupt_rate_per_min, activity_ratio, centroid_median_hz

## 評価
- 計画: kfold-3

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2, epochs = 3000, learning_rate = 0.01, threshold_cv_folds = 5)[input | features: normal_features, labels: null][output | latent, decoded, residual, anomaly_score]
