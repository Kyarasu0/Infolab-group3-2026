// 数式: KaTeX で、LaTeX の式を表示する(式は、functions/model-formulas.ts の固定の文字列だけを渡す)
import katex from "katex";
import "katex/dist/katex.min.css";

import styles from "./Formula.module.css";

export function Formula({ title, latex }: { title: string; latex: string }) {
  const html = katex.renderToString(latex, { displayMode: true, throwOnError: false });
  return (
    <figure className={styles.formula}>
      <figcaption className={styles.title}>{title}</figcaption>
      <div className={styles.body} dangerouslySetInnerHTML={{ __html: html }} />
    </figure>
  );
}
