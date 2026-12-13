# lstm-only
LSTM だけで、通常か異常かを判定する(状態の当てものはしない)。続いた3つの記録を、1つの並び(系列)として見る

## データ
- データセット: sushida-version1
- 高いとみなす点: 4
- 系列の長さ: 3
- 続きとみなす間隔(分): 30
- 特徴量: n_events, speed, speed_cv, strength_median_g, strength_cv, strength_top10_g, interrupt_rate_per_min, activity_ratio, centroid_median_hz, coverage

## 評価
- 計画: kfold-5

## パイプライン
1. LSTM(latent_dim = 4, hidden_size = 16)[input | features: normal_features, labels: null][output | anomaly_score]
