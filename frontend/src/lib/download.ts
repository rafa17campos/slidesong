/**
 * Download what a POST answers: a hidden form sent into a hidden frame, so the browser saves the file as it comes
 * and the page stays. A backup is a POST so that another site's page cannot have one made (the server checks where
 * a POST comes from). The frame loads a page only when the answer is not a file: then `onError` gets its message.
 */
export function postDownload(url: string, onError: (detail?: string) => void) {
  const frame = document.createElement("iframe");
  frame.name = `download-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  frame.hidden = true;
  const form = document.createElement("form");
  form.method = "post";
  form.action = url;
  form.target = frame.name;
  form.hidden = true;
  document.body.append(frame, form);
  const gone = window.setTimeout(() => frame.remove(), 3_600_000); // a file came: nothing loads in the frame
  frame.addEventListener("load", () => {
    const doc = frame.contentDocument;
    if (!doc || doc.location.href === "about:blank") return; // the empty frame, before the answer
    let detail: unknown;
    try {
      detail = (JSON.parse(doc.body.textContent ?? "") as { detail?: unknown }).detail;
    } catch {
      detail = undefined;
    }
    onError(typeof detail === "string" ? detail : undefined);
    window.clearTimeout(gone);
    frame.remove();
  });
  form.submit();
  form.remove();
}
