# ADR-0017: The app sends trade requests through the relay the user chooses

**Status:** Accepted (2026-12-27)

## Context

Every trade search, fetch and exchange goes out from the address of the machine on which the app runs, and the trade
site counts its requests together with every other program on that address
([ADR-0012](ADR-0012-background-trade-searches.md), Context). A user can run a small server in his own network, on
another machine with another address, and let the app send its trade requests through it. With several such
machines, the app can go on with the next one when one is off.

A relay is close to the proxy the app already runs ([ADR-0004](ADR-0004-process-boundary.md)): it is another
service next to the app, and it passes the same trade requests. But a relay is a different program run by someone
else, reachable over the network, while the proxy of the app only answers the app's own page
([ADR-0009](ADR-0009-local-server-accepts-only-its-own-page.md)), so it needs its own rules for who may use it and
what it may pass.

## Decision

**1. The setting holds addresses, one per line, and the app uses the first relay that answers.** The addresses stand
in `relayServers` of [the price overlay settings](../../../docs/settings.md#price-overlay). A line the app cannot
use is reported under the field and left out, so one typo does not stop the other relays. The app tries the
relays in the order of the lines and goes on to the next one only when a relay gives no answer that the app can use.
While a relay answers, the app stays on it. Reason: the point of several addresses is a machine that is off, not a
share of the requests, so there is no round robin.

**2. A relay without a usable answer, or with none set, means 502, not the direct path.** When the setting stands and
no relay answers, the app reports the error of the proxy and sends nothing to the trade site itself. Reason: the
user turned the relay on for a reason, and the app must not quietly drop it.

**3. A request to a relay holds no cookie of the user.** The app sends only `accept` and `content-type`, and
answers keep the `x-rate-limit*` and `retry-after` headers. The trade site sees the address of the relay, and a
request through it works as an anonymous user: a search of the official site answered on 2026-12-27 with 50 results
and rate limit headers without any cookie. Reason: the point of the relay is another address, not another account,
and `useSessionCookies: official` of the direct path stays as [ADR-0004](ADR-0004-process-boundary.md) states it.

**4. A relay in a private network may use `http`, every other relay needs `https`.** The private networks are the
ranges that stand in `isPrivateHost` in `app/ipc/relay-address.ts`: the loopback, a private or link local IPv4 or
IPv6 range, a carrier grade network, and the names under `.local`, `.lan` and `.home.arpa`. The token a user
wished to send over `http` inside his own network travels in the `x-relay-token` header, never in the address of
a request. Reason: TLS of a hostname in a private network is hard to get, and the paths of a home network do not
leave the house.

**5. The service of a relay only passes paths under `/api/trade2/` of the hosts of the trade site.** The service
refuses a request with another host, another path, a redirect answer, or a body that is too large, and it needs the
token of its configuration on every request. Reason: a service that an operator runs for the app alone must not
become an open proxy for anything else, and the checks of [the runbook](../runbooks/relay-server.md) start there.

## Consequences

- A user needs `relayServers`, and needs no relay for the app to work: an empty setting uses the direct path as
  before.
- A request through a relay is anonymous, so its rate limits are the ones of the address of the relay and its
  `x-rate-limit-ip` rules, not the user's login. The account's own limits of the direct path do not change.
- The answer of a relay can be late by its own timeouts, and the app still bounds every request by its own
  `forwardTimeout`.
- `app/main/specs/relay.test.ts`, `relay-response.test.ts`, `proxy-relay.test.ts`, `relay-address.test.ts` and
  `services/relay/tests/` check these decisions with fake transports and fake upstream hosts.

## Alternatives rejected

- **A round robin over the relays.** Several addresses give a stand-in for a machine that is off, not a share of
  the limits, so a rotation would take requests away from the first relay for no gain.
- **A fallback to the direct path when no relay answers.** A relay failure would quietly send every request from
  the user's own address again.
- **The user's session cookie through the relay.** It would put the login of the user into another program and its
  logs, the opposite of another address.

## Related

- [Relay server runbook](../runbooks/relay-server.md): the service, its settings and its checks.
- [The relay service files](../../../services/relay/README.md): the package of the service.
- [ADR-0004](ADR-0004-process-boundary.md): the boundary of the processes of the app.
- [ADR-0005](ADR-0005-proxy-hosts-and-trade-rate-limits.md): the hosts of the trade site and the rate limits.
