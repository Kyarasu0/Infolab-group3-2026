// 項目1つの入力: 種類(5段階・数値・選択肢・自由記述)に合わせた入力を出す
import type { Feature } from "@/functions/api-types";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import { ChoiceInput } from "../../2-Molecules/04-ChoiceInput/ChoiceInput";
import { FieldBlock } from "../../2-Molecules/05-FieldBlock/FieldBlock";
import { ScaleInput } from "../../2-Molecules/03-ScaleInput/ScaleInput";

interface AnswerFieldProps {
  feature: Feature;
  value: number | string | undefined;
  onChange: (value: number | string) => void;
}

// 数値の項目の、範囲と単位の補足
function numberHint(feature: Feature): string {
  const parts = [];
  if (feature.min_value !== null || feature.max_value !== null) parts.push(`範囲: ${feature.min_value ?? "−"}〜${feature.max_value ?? "−"}`);
  if (feature.unit) parts.push(`単位: ${feature.unit}`);
  return parts.join(" / ");
}

export function AnswerField({ feature, value, onChange }: AnswerFieldProps) {
  return (
    <FieldBlock label={feature.name} description={feature.description || undefined} hint={feature.kind === "number" ? numberHint(feature) : undefined}>
      {feature.kind === "scale" && <ScaleInput value={typeof value === "number" ? value : null} onChange={onChange} labels={feature.options} />}
      {feature.kind === "choice" && <ChoiceInput options={feature.options} value={typeof value === "string" ? value : null} onChange={onChange} />}
      {feature.kind === "number" && (
        <TextField type="number" inputMode="decimal" step="any" aria-label={feature.name} value={value ?? ""}
          min={feature.min_value ?? undefined} max={feature.max_value ?? undefined} onChange={(event) => onChange(event.target.value)} />
      )}
      {feature.kind === "text" && <TextField multiline aria-label={feature.name} maxLength={2000} value={value ?? ""} onChange={(event) => onChange(event.target.value)} />}
    </FieldBlock>
  );
}
