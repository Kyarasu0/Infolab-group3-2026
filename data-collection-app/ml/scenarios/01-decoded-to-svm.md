# 01-decoded-to-svm
AEで復号した値(通常パターンに寄せた値)をSVMに入れる

- 乖離ゲート: あり

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)
2. SVM <- decoded
3. Clustering <- decoded
