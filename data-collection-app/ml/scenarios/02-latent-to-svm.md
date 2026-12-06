# 02-latent-to-svm
AEで圧縮した潜在ベクトルをSVMに入れ、その後サブタイプをクラスタリングする

- 乖離ゲート: あり

## データ
- データセット: data-version1
- 高いとみなす点: 4

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)[input | features: normal_features, labels: null][output | latent, decoded, residual, anomaly_score]
2. SVM[input | features: latent, labels: fatigue_point, stress_point][output | state]
3. Clustering[input | features: latent, labels: null][output | subtype]
