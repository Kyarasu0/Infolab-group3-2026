// 特徴量の答え方の種類と、画面の表示名(3-Shared/concept/feature-kinds.json)
import kinds from "@shared/concept/feature-kinds.json";
import type { FeatureKind } from "@/functions/api-types";

export interface FeatureKindInfo { name: FeatureKind; label: string; description: string }

export const FEATURE_KINDS = kinds as FeatureKindInfo[];

export const kindLabel = (kind: FeatureKind): string => FEATURE_KINDS.find((entry) => entry.name === kind)?.label ?? kind;
