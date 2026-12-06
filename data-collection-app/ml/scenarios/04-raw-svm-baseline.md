# 04-raw-svm-baseline
AEを使わず、元の値をそのままSVMに入れる(比較の基準)

## データ
- データセット: data-version1
- 高いとみなす点: 4

## パイプライン
1. SVM[input | features: features, labels: fatigue_point, stress_point][output | state]
2. Clustering[input | features: features, labels: null][output | subtype]
