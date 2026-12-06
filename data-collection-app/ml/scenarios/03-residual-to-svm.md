# 03-residual-to-svm
元の値と復号後の差(どの特徴がズレたか)をSVMに入れる

- 乖離ゲート: あり

## パイプライン
1. AutoEncoder(latent_dim = 4, hidden_layers = 2)
2. SVM <- residual
3. Clustering <- residual
