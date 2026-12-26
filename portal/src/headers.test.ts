import { describe, expect, it } from "vitest";
import page from "../index.html?raw";
import { headersFor, hostFiles } from "./headers";

const policy = async (html: string, identityServer?: string) =>
  (await headersFor(html, identityServer))["Content-Security-Policy"];
/** The checksum of the letter "a". */
const a = "'sha256-ypeBEsobvcr6wjGzmiPcTaeG7/gUfE5yuYB3ha/uSLs='";

describe("What a web host says with every page", () => {
  it("allows the files of the site and the inline parts of its page, and nothing else", async () => {
    const said = await policy(
      '<style>a</style><script>a</script><script src="/x.js"></script>',
    );
    expect(said).toContain("default-src 'none';");
    expect(said).toContain(`script-src 'self' ${a};`);
    expect(said).toContain(`style-src 'self' ${a};`);
    expect(said).toContain("connect-src 'self';");
    expect(said).toContain("frame-ancestors 'none'");
    expect(said).not.toMatch(/unsafe|https?:|\*/);
  });
  it("knows the two inline parts of the real page", async () => {
    expect((await policy(page)).match(/sha256-/g)).toHaveLength(2);
  });
  it("lets a portal with a sign-in ask its identity server", async () => {
    expect(await policy("", "https://id.example.com/auth/")).toContain(
      "connect-src 'self' https://id.example.com;",
    );
  });
  it("is the same for every host", async () => {
    const headers = await headersFor(page);
    const files = hostFiles(headers);
    const [rule] = JSON.parse(files["vercel.json"]).headers;
    expect(rule.source).toBe("/(.*)");
    expect(rule.headers).toEqual(
      Object.entries(headers).map(([key, value]) => ({ key, value })),
    );
    const [path, ...lines] = files._headers.trimEnd().split("\n");
    expect(path).toBe("/*");
    expect(lines).toEqual(
      Object.entries(headers).map(([key, value]) => `  ${key}: ${value}`),
    );
  });
});
