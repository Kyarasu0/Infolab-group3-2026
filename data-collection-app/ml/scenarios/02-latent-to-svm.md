# 02-latent-to-svm
AEで圧縮した潜在ベクトルをSVMに入れ、その後サブタイプをクラスタリングする

- 乖離ゲート: あり

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)
2. SVM <- latent
3. Clustering <- latent
