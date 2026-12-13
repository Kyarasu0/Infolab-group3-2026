# ae-only
AE だけで、通常か異常かを判定する(状態の当てものはしない)。寿司打の1記録を、1サンプルとして見る。通常10件前後で学習して、異常を見つけられるかを調べる

## データ
- データセット: sushida-version1
- 特徴量: n_events, speed, speed_cv, strength_median_g, strength_cv, strength_top10_g, interrupt_rate_per_min, activity_ratio, centroid_median_hz, coverage

## 評価
- 計画: leave-one-out

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2, epochs = 3000, learning_rate = 0.01, threshold_cv_folds = 5)[input | features: normal_features, labels: null][output | anomaly_score]
