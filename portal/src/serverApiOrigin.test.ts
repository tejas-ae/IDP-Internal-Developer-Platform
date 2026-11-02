import { describe, expect, it } from "vitest";
import { serverApiOrigin } from "./serverApiOrigin";

describe("server API origin", () => {
  it("keeps the existing API default", () => {
    expect(serverApiOrigin(undefined)).toBe("http://127.0.0.1:58001");
  });
  it("selects an explicit loopback port without a path", () => {
    expect(serverApiOrigin("http://127.0.0.1:54321/")).toBe(
      "http://127.0.0.1:54321",
    );
  });
  it.each([
    "",
    "http://remote.example:54321",
    "http://127.0.0.1:0",
    "http://127.0.0.1:65536",
    "http://user:secret@127.0.0.1:54321",
    "http://127.0.0.1:54321/api",
    "http://127.0.0.1:54321?token=secret",
    "http://127.0.0.1:54321#fragment",
  ])("rejects an unsafe or ambiguous origin", (origin) => {
    expect(() => serverApiOrigin(origin)).toThrow(
      "explicit loopback HTTP port",
    );
  });
});
