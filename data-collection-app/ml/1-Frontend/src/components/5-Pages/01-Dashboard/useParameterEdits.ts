import { useEffect, useMemo, useState } from "react";

import type { ParameterSet } from "@/functions/api-types";

type Texts = Record<string, Record<string, string>>;

const toTexts = (parameters: ParameterSet | null): Texts => Object.fromEntries(
  Object.entries(parameters ?? {}).map(([model, values]) => [
    model, Object.fromEntries(Object.entries(values).map(([key, value]) => [key, String(value)])),
  ]));

// モデルのカードで直した調整用の値を持つ。元の値(学習に使った値)と違うところだけを、学習の上書きとして返す
export function useParameterEdits(base: ParameterSet | null) {
  const [texts, setTexts] = useState<Texts>({});
  const baseKey = JSON.stringify(base);
  useEffect(() => setTexts(toTexts(base)), [baseKey]);   // eslint-disable-line react-hooks/exhaustive-deps

  const original = useMemo(() => toTexts(base), [baseKey]);   // eslint-disable-line react-hooks/exhaustive-deps

  // 直した欄の文字を、元の値の型(数値か文字)に戻す。数値にできなければ、エラーの文を返す
  const overrides = useMemo(() => {
    const result: ParameterSet = {};
    for (const [model, values] of Object.entries(texts)) {
      for (const [key, text] of Object.entries(values)) {
        if (text === original[model]?.[key]) continue;
        const isNumber = typeof base?.[model]?.[key] === "number";
        if (isNumber && (text.trim() === "" || Number.isNaN(Number(text)))) return { error: `数値で入力してください: ${model}.${key}` };
        (result[model] ??= {})[key] = isNumber ? Number(text) : text.trim() === "null" ? null : text;
      }
    }
    return { value: result };
  }, [texts, original, base]);

  return {
    texts, original,
    change: (model: string, key: string, text: string) => setTexts((current) => ({ ...current, [model]: { ...current[model], [key]: text } })),
    reset: () => setTexts(original),
    changed: overrides.error !== undefined || Object.keys(overrides.value ?? {}).length > 0,
    error: overrides.error ?? null,
    overrides: overrides.value ?? {},
  };
}
