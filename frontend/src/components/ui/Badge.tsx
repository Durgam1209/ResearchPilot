import type { ReactNode } from "react";

interface BadgeProps {
  tone?: "active" | "archived" | "ok" | "warning" | "error" | "neutral";
  children: ReactNode;
}

export function Badge({ tone = "neutral", children }: BadgeProps) {
  return <span className={`rp-badge rp-badge-${tone}`}>{children}</span>;
}
