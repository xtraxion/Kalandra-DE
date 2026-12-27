/** The relay server addresses of the setting, one per line, without the empty lines. */
export function relayServerAddresses(settings: string): string[] {
  return settings
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Returns the first address of the setting that is not an HTTPS address without a user name, a password, a query or a fragment. */
export function invalidRelayServer(settings: string): string | undefined {
  for (const address of relayServerAddresses(settings)) {
    let url: URL;
    try {
      url = new URL(address);
    } catch {
      return address;
    }
    if (
      url.protocol !== "https:" ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    ) {
      return address;
    }
  }
  return undefined;
}
