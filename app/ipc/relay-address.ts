/** The address of a relay server, as the setting holds it. */
export interface RelayAddress {
  /** The address of the relay, without the token. */
  url: string;
  /** Whether the address uses TLS. */
  secure: boolean;
  /** The token the relay asks for, if the address holds one. */
  token?: string;
}

const PRIVATE_HOST_SUFFIXES = [".local", ".lan", ".home.arpa"];
const TOKEN_PATTERN = /^[A-Za-z0-9_-]{12,128}$/;

/** Whether the host is an IPv6 address of the local network. */
function isPrivateIpv6(host: string): boolean {
  const address = host.toLowerCase();
  if (address === "::1" || address === "::") return true;
  // fc00::/7 holds the addresses that a local network gives itself
  if (/^f[cd][0-9a-f]{2}:/.test(address)) return true;
  // fe80::/10 holds the link local addresses
  if (/^fe[89ab][0-9a-f]:/.test(address)) return true;
  return false;
}

/** Whether the host is inside a private network, where a relay without TLS stays in the local network. */
export function isPrivateHost(host: string): boolean {
  const name = host.toLowerCase().replace(/^\[|\]$/g, "");
  if (name === "localhost") return true;
  if (name.includes(":")) return isPrivateIpv6(name);
  if (PRIVATE_HOST_SUFFIXES.some((suffix) => name.endsWith(suffix)))
    return true;
  const parts = name.split(".");
  if (parts.length !== 4) return false;
  if (parts.some((part) => !/^\d{1,3}$/.test(part))) return false;
  const numbers = parts.map(Number);
  if (numbers.some((number) => number > 255)) return false;
  const [first, second] = numbers;
  if (first === 10 || first === 127) return true;
  if (first === 100 && second >= 64 && second <= 127) return true;
  if (first === 192 && second === 168) return true;
  if (first === 172 && second >= 16 && second <= 31) return true;
  if (first === 169 && second === 254) return true;
  return false;
}

/** Parses one line of the setting; returns undefined when the line is not a usable address. */
export function parseRelayAddress(line: string): RelayAddress | undefined {
  const text = line.trim();
  if (!text) return undefined;
  const hasScheme = text.includes("://");
  let url: URL;
  try {
    url = new URL(hasScheme ? text : `http://${text}`);
  } catch {
    return undefined;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return undefined;
  if (url.username || url.password || url.search || url.hash) return undefined;
  if (!url.hostname) return undefined;
  const secure = url.protocol === "https:";
  if (!secure && !isPrivateHost(url.hostname)) return undefined;
  const parts = url.pathname.split("/").filter(Boolean);
  if (!parts.length) {
    return { url: `${url.protocol}//${url.host}/relay`, secure };
  }
  if (parts[0] !== "relay" || parts.length > 2) return undefined;
  const token = parts[1];
  if (parts.length === 2 && !TOKEN_PATTERN.test(token)) return undefined;
  const base = `${url.protocol}//${url.host}/relay`;
  return token ? { url: base, secure, token } : { url: base, secure };
}

/** The addresses of the setting, one per line, without the empty lines. */
export function relayAddresses(settings: string): string[] {
  return settings
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Returns the first line of the setting that is not a usable relay address. */
export function invalidRelayAddress(settings: string): string | undefined {
  for (const line of relayAddresses(settings)) {
    if (!parseRelayAddress(line)) return line;
  }
  return undefined;
}
