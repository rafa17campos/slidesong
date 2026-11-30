import { ChevronDown } from "lucide-react";
import { type ReactNode } from "react";

export function Section({
  icon,
  title,
  summary,
  open,
  children,
}: {
  icon: ReactNode;
  title: string;
  summary: string;
  open: boolean;
  children: ReactNode;
}) {
  return (
    <details className="sect" open={open}>
      <summary>
        <span className="t">
          {icon} {title}
        </span>
        <span className="s truncate">{summary}</span>
        <ChevronDown className="ico chev" aria-hidden />
      </summary>
      <div className="sect-body">{children}</div>
    </details>
  );
}
