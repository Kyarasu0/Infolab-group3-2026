# 05-dagmm-to-svm
DAGMM(教師なし)で乖離を測り、乖離のある窓だけをSVMで状態に分けて、サブタイプをクラスタリングする

- 乖離ゲート: あり

## データ
- データセット: data-version1
- 高いとみなす点: 4

## パイプライン
1. DAGMM(n_components = 3)[input | features: normal_features, labels: null][output | anomaly_score]
2. SVM[input | features: features, labels: fatigue_point, stress_point][output | state]
3. Clustering[input | features: features, labels: null][output | subtype]
