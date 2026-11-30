import type { ReactNode } from "react";

interface PanelProps {
  title?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  noPadding?: boolean;
}

export function Panel({ title, actions, children, className = "", noPadding = false }: PanelProps) {
  return (
    <section className={`rp-panel ${className}`.trim()}>
      {(title || actions) && (
        <div className="rp-panel-header">
          {title ? <h2 className="rp-panel-title">{title}</h2> : <span />}
          {actions && <div>{actions}</div>}
        </div>
      )}
      <div className={noPadding ? "" : "rp-panel-body"}>{children}</div>
    </section>
  );
}
