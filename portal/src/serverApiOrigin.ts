export function serverApiOrigin(value: string | undefined): string {
  const origin = value ?? "http://127.0.0.1:58001";
  const match = /^http:\/\/127\.0\.0\.1:([1-9][0-9]{0,4})\/?$/.exec(origin);
  if (!match || Number(match[1]) > 65535)
    throw Error("The portal API origin must be an explicit loopback HTTP port");
  return `http://127.0.0.1:${match[1]}`;
}
