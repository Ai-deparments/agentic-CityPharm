/* A pretend EventSource for tests: it keeps every stream a page opens; a test sends events into one, or breaks it.
   (jsdom has no EventSource.) */
import { act } from "@testing-library/react";
import { vi } from "vitest";

export class FakeEventSource {
  static opened: FakeEventSource[] = [];
  url: string;
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.opened.push(this);
  }

  close(): void {
    this.closed = true;
  }

  send(event: object): void {
    act(() => this.onmessage?.({ data: JSON.stringify(event) }));
  }

  open(): void {
    act(() => this.onopen?.());
  }

  fail(): void {
    act(() => this.onerror?.());
  }

  static install(): void {
    FakeEventSource.opened = [];
    vi.stubGlobal("EventSource", FakeEventSource);
  }

  static last(): FakeEventSource {
    return FakeEventSource.opened[FakeEventSource.opened.length - 1];
  }
}
