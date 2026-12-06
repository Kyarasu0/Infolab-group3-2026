// 層の大きさ(ユニット数)を、棒の高さで見せる。入力から圧縮へ細くなり、復元で戻る様子が分かる
import styles from "./LayerFunnel.module.css";

interface LayerFunnelProps {
  sizes: number[];          // 入力 → … → 圧縮(エンコーダーの層の大きさ)
  decoder?: boolean;        // true なら、圧縮から入力へ戻る分も、並べる(AE)
}

export function LayerFunnel({ sizes, decoder = true }: LayerFunnelProps) {
  const latentIndex = sizes.length - 1;
  const bars = decoder ? [...sizes, ...sizes.slice(0, -1).reverse()] : sizes;
  const biggest = Math.max(...bars, 1);
  return (
    <div className={styles.funnel} role="img" aria-label={`層の大きさ: ${bars.join(" → ")}`}>
      {bars.map((size, index) => {
        const kind = index === latentIndex ? "latent" : index < latentIndex ? "encoder" : "decoder";
        return (
          <div key={index} className={styles.column}>
            <span className={styles.value}>{size}</span>
            <span className={`${styles.bar} ${styles[kind]}`} style={{ height: `${Math.max(8, (size / biggest) * 64)}px` }} />
          </div>
        );
      })}
    </div>
  );
}
