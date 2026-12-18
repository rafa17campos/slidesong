import { postDownload } from "./download";

describe("postDownload", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("sends a POST form, with the query, into a hidden frame, and leaves no form behind", () => {
    const sent: HTMLFormElement[] = [];
    vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(function (this: HTMLFormElement) {
      sent.push(this);
    });
    postDownload("/api/backup?videos=true&project=p-1", () => {});
    expect(sent).toHaveLength(1);
    const form = sent[0]!;
    expect(form.method).toBe("post");
    expect(new URL(form.action).pathname + new URL(form.action).search).toBe(
      "/api/backup?videos=true&project=p-1",
    );
    const frame = document.querySelector("iframe")!;
    expect(frame.hidden && frame.name === form.target).toBe(true);
    expect(document.querySelector("form")).toBeNull();
  });

  it("says the server's message when the answer is a page, not a file", () => {
    vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(() => {});
    const errors: (string | undefined)[] = [];
    postDownload("/api/backup", (d) => errors.push(d));
    const frame = document.querySelector("iframe")!;
    const page = (href: string, text: string) =>
      ({ location: { href }, body: { textContent: text } }) as unknown as Document;
    const doc = vi.spyOn(frame, "contentDocument", "get").mockReturnValue(page("about:blank", ""));
    frame.dispatchEvent(new Event("load")); // the empty frame first: nothing to say yet
    expect(errors).toEqual([]);
    doc.mockReturnValue(page("http://x/api/backup", JSON.stringify({ detail: "A backup is being made" })));
    frame.dispatchEvent(new Event("load"));
    expect(errors).toEqual(["A backup is being made"]);
    expect(document.querySelector("iframe")).toBeNull();
  });
});
