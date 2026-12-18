import type { CSSProperties } from "react";

/**
 * A photo filling its box as a cover (see `.photo > .ph` and the shot layouts in the styles), loaded only when
 * it nears the screen. Decorative: what it shows is said by the button or label around it. Without a source,
 * the empty box (the stage colour shows).
 */
export function Pic({
  src,
  className = "ph",
  lazy = true,
  style,
}: {
  src: string | null | undefined;
  className?: string;
  lazy?: boolean;
  style?: CSSProperties;
}) {
  if (!src) return <div className={className} style={style} />;
  return (
    <img
      // `pic`: not a target of its own (no «Save image» on a long press, no drag): taps and swipes reach its box
      className={`pic ${className}`}
      src={src}
      alt=""
      loading={lazy ? "lazy" : undefined}
      decoding="async"
      draggable={false}
      style={style}
    />
  );
}
