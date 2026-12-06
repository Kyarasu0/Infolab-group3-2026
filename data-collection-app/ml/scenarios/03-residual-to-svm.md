# 03-residual-to-svm
元の値と復号後の差(どの特徴がズレたか)をSVMに入れる

- 乖離ゲート: あり

## データ
- データセット: data-version1
- 高いとみなす点: 4

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)[input | features: normal_features, labels: null][output | latent, decoded, residual, anomaly_score]
2. SVM[input | features: residual, labels: fatigue_point, stress_point][output | state]
3. Clustering[input | features: residual, labels: null][output | subtype]
