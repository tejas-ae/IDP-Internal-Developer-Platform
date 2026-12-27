const checksum = async (text: string) => {
  const sum = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(text),
  );
  return ` 'sha256-${btoa(String.fromCharCode(...new Uint8Array(sum)))}'`;
};

/**
 * What a web host says with every page. A page may load its own files and nothing else, no other site can show
 * it in a frame, and the browser stays with HTTPS. The few inline lines of index.html are allowed by their
 * checksum, so a script that somebody slips in does not run.
 */
export async function headersFor(page: string, identityServer?: string) {
  const inline = async (tag: "script" | "style") => {
    const parts = page.matchAll(new RegExp(`<${tag}>(.*?)</${tag}>`, "gs"));
    return (await Promise.all([...parts].map((x) => checksum(x[1])))).join("");
  };
  // A portal with a sign-in also asks its identity server for tokens.
  const identity = identityServer ? ` ${new URL(identityServer).origin}` : "";
  return {
    "Content-Security-Policy": [
      "default-src 'none'",
      `script-src 'self'${await inline("script")}`,
      `style-src 'self'${await inline("style")}`,
      "font-src 'self'",
      "img-src 'self'",
      `connect-src 'self'${identity}`,
      "base-uri 'none'",
      "form-action 'none'",
      "frame-ancestors 'none'",
    ].join("; "),
    // Without the subdomains. The services of the platform may have one, and they still speak plain HTTP.
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
  };
}

/** The same for Vercel, and for Netlify and Cloudflare Pages. */
export function hostFiles(headers: Record<string, string>) {
  const list = Object.entries(headers);
  return {
    "vercel.json": JSON.stringify(
      {
        headers: [
          {
            source: "/(.*)",
            headers: list.map(([key, value]) => ({ key, value })),
          },
        ],
      },
      null,
      2,
    ),
    _headers: ["/*", ...list.map(([k, v]) => `  ${k}: ${v}`), ""].join("\n"),
  };
}
