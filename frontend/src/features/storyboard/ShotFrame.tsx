import type { ReactNode } from "react";

import { assetUrl } from "@/api/client";
import { Pic } from "@/components/ui/Pic";
import type { FrameData } from "@/lib/storyboard";

/**
 * The shot as the video will frame it, inside a 16:9 box: two halves (diptych), one or two album prints with
 * their handwritten text, a portrait photo on a blurred copy of itself (whole-photo moves), or the photo
 * filling the frame. Used by the storyboard tiles (thumbnails) and the shot editor (previews).
 */
export function ShotFrame({
  frame: f,
  big = false,
  className = "",
  children,
}: {
  frame: FrameData;
  big?: boolean;
  className?: string;
  children?: ReactNode;
}) {
  const src = (id: string | null | undefined, large = big) =>
    id ? assetUrl(id, large ? "preview" : "thumbnail") : null;
  // the editor's preview is the one photo on screen: no reason to wait for it
  const lazy = !big;
  let layout: ReactNode;
  switch (f.layout) {
    case "prints":
      layout = (
        <div className={`lay prints ${f.prints.length === 1 ? "single" : ""}`}>
          <Pic className="bgblur" src={src(f.blur, false)} lazy={lazy} />
          {f.prints.map((id, k) => (
            <div key={k} className={`print ${k ? "r2" : "r1"}`}>
              <Pic className="pimg" src={src(id)} lazy={lazy} />
              <div className="cap">{f.captions[k] ?? ""}</div>
            </div>
          ))}
        </div>
      );
      break;
    case "diptych":
      layout = (
        <div className="lay">
          {f.halves.map((id, k) => (
            <Pic key={k} className="half" src={src(id)} lazy={lazy} />
          ))}
        </div>
      );
      break;
    case "portrait":
      layout = (
        <div className="lay portrait">
          <Pic className="bgblur" src={src(f.asset, false)} lazy={lazy} />
          <Pic className="pp" src={src(f.asset)} lazy={lazy} style={{ aspectRatio: String(f.aspect) }} />
        </div>
      );
      break;
    case "photo":
      layout = <Pic className="ph" src={src(f.asset)} lazy={lazy} style={{ objectPosition: f.position }} />;
  }
  return (
    <div className={`photo frame-169 ${className}`}>
      {layout}
      {children}
    </div>
  );
}
