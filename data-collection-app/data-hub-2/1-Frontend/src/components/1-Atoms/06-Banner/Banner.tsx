// お知らせの帯: 注意(warn)と、案内(info)
import type { HTMLAttributes } from "react";

import styles from "./Banner.module.css";

interface BannerProps extends HTMLAttributes<HTMLDivElement> { tone?: "warn" | "info" }

export function Banner({ tone = "info", className, ...rest }: BannerProps) {
  return <div role={tone === "warn" ? "alert" : undefined} className={[styles.banner, styles[tone], className ?? ""].filter(Boolean).join(" ")} {...rest} />;
}
