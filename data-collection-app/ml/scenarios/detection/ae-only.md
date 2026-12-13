# ae-only
AE だけで、通常か異常かを判定する(状態の当てものはしない)。寿司打の1記録を、1サンプルとして見る

## データ
- データセット: sushida-version1
- 高いとみなす点: 4
- 特徴量: n_events, speed, speed_cv, strength_median_g, strength_cv, strength_top10_g, interrupt_rate_per_min, activity_ratio, centroid_median_hz, coverage

## 評価
- 計画: kfold-5

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)[input | features: normal_features, labels: null][output | anomaly_score]
