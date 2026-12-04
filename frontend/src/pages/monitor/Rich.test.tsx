import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Rich } from "./Rich";

function html(text: string): string {
  const { container, unmount } = render(<Rich text={text} />);
  const out = container.innerHTML;
  unmount();
  return out;
}

describe("an answer as the old page showed it", () => {
  it("makes paragraphs, lists and bold, and drops a heading's #", () => {
    expect(html("# Title\n\n- one\n* two\n1. three\n2) four\n\nText **b** line\n#tag\n---\n-nospace\n   • bullet"))
      .toBe("<p>Title</p><ul><li>one</li><li>two</li><li>three</li><li>four</li></ul><p>Text <b>b</b> line</p>"
        + "<p>tag</p><p>---</p><p>-nospace</p><ul><li>bullet</li></ul>");
  });

  it("links http(s) addresses in a new tab, leaving a sentence's full stop outside", () => {
    expect(html("see https://example.com/a?b=1&c=2. and **bold <x>**")).toBe(
      '<p>see <a href="https://example.com/a?b=1&amp;c=2" target="_blank" rel="noopener noreferrer">'
      + "https://example.com/a?b=1&amp;c=2</a>. and <b>bold &lt;x&gt;</b></p>");
  });

  it("never turns text into markup or a script link", () => {
    expect(html('<img src=x onerror="alert(1)"> javascript:alert(1) HTTPS://X.IO'))
      .toBe("<p>&lt;img src=x onerror=\"alert(1)\"&gt; javascript:alert(1) HTTPS://X.IO</p>");
  });

  it("shows nothing for nothing", () => {
    expect(html("")).toBe("");
    expect(html("  \n ")).toBe("");
  });
});
