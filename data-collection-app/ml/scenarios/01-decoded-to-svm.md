# 01-decoded-to-svm
AEで復号した値(通常パターンに寄せた値)をSVMに入れる

- 乖離ゲート: あり

## データ
- データセット: data-version1
- 高いとみなす点: 4

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)[input | features: normal_features, labels: null][output | latent, decoded, residual, anomaly_score]
2. SVM[input | features: decoded, labels: fatigue_point, stress_point][output | state]
3. Clustering[input | features: decoded, labels: null][output | subtype]
