import {
  invalidRelayAddress,
  relayAddresses,
} from "@ipc/relay-address";

/** The relay server addresses of the setting, one per line, without the empty lines. */
export function relayServerAddresses(settings: string): string[] {
  return relayAddresses(settings);
}

/** Returns the first address of the setting that the app cannot use. */
export function invalidRelayServer(settings: string): string | undefined {
  return invalidRelayAddress(settings);
}
