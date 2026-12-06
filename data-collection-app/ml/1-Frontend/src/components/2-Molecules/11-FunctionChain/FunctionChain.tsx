// モデルの中で通る関数を、矢印つきの部品の並びで見せる(部品にマウスを乗せると説明が出る)
import { kindLabel, type ChainStep } from "@/functions/model-chain";
import styles from "./FunctionChain.module.css";

export function FunctionChain({ steps }: { steps: ChainStep[] }) {
  return (
    <ol className={styles.chain}>
      {steps.map((step, index) => (
        <li key={index} className={`${styles.step} ${styles[step.kind]}`} title={step.detail}>
          <span className={styles.kind}>{kindLabel(step.kind)}</span>
          <strong className={styles.title}>{step.title}</strong>
          {step.detail && <span className={styles.detail}>{step.detail}</span>}
        </li>
      ))}
    </ol>
  );
}
