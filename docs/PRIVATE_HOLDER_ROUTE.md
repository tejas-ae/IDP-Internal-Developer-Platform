# Private route for the original holders

Current decision, October 22: continue without Tailscale. The proposal below is optional historical preparation; account creation, installation and enrollment are no longer next steps. No alternative network product is selected or configured automatically. Actual remote connectivity remains unverified. Continue with [valid publisher requests](ECR_WRITE_PROBES.md).

Prepared October 22, 2026 after the owner confirmed no existing shared route. This is a reviewed proposal and tested transport adapter, not an installed VPN or access grant. The original catalog/journals remain on the Mac. Existing workloads, IAM and shared resources stay in place.

## Proposed path

| Source | Private destination | Mac forwarding | Original listener |
| --- | --- | --- | --- |
| Ephemeral GitHub holding job, `tag:idp-publisher-holder` | Mac's exact Tailscale IPv4, TCP 5443 | Raw TCP Serve forward | `127.0.0.1:15443`, publisher only |
| Selected EKS holder, `tag:idp-runner-holder` | Same exact IPv4, TCP 5444 | Raw TCP Serve forward | `127.0.0.1:15444`, runner only |

Use separate ports to make holder selection independent of arrival order. TLS terminates only at the original operator; raw forwarding preserves the reviewed private CA, hostname, leaf pin, protocol and purpose-token checks. Neither a route nor a network tag replaces original-action admission or effective AWS permission checks.

Tailscale [Serve](https://tailscale.com/docs/features/tailscale-serve) limits exposure to the tailnet. Public Funnel, HTTP/TLS termination, a public database, SSH access, exit nodes, subnet routing and VPC/Kubernetes control-plane exposure are outside this proposal. No custom domain is needed: the private certificate name is passed as the TLS server name without a DNS lookup.

The Mac client supplies its owner-reviewed exact assigned IPv4. Addresses in the overlay range are not proof of identity; [Tailscale documents the range and reserved addresses](https://tailscale.com/docs/reference/reserved-ip-addresses). Never select an arbitrary example address or Quad100.

## Restricted container path

The runner uses [userspace networking](https://tailscale.com/docs/concepts/userspace-networking). Run the daemon as a child process in the same holder container, using a private Unix socket, memory-only state and `127.0.0.1:1055` SOCKS5. No second container, root, NET_ADMIN, host networking, TUN device or Kubernetes operator is proposed; original Pod readers still require one container.

An explicitly reviewed holder profile can add `userspace_proxy: {"address":"127.0.0.1","port":1055}`. Only the local literal proxy and nonreserved overlay IPv4 targets are supported. The adapter sends a literal IPv4 CONNECT request, rejects authentication/domain/ambiguous replies, and uses the shorter connection/action deadline. It never reads ambient proxy variables, falls back to direct traffic or changes TLS verification. The default direct path remains unchanged.

The adapter is tested through a simulated local proxy with real end-to-end TLS. It does not start Tailscale or establish a real tailnet connection. Exact daemon version/binary digest, container packaging and admitted original Pod still need review before installation. Its network key must be separate from AWS/Pod Identity and purpose tokens.

## Existing egress boundary

Saved foundation source permits node outbound TCP 443 through the existing NAT, plus VPC DNS. This is source configuration, not fresh cloud readback. Tailscale documents [control and encrypted DERP relay traffic over TCP 443](https://tailscale.com/docs/reference/faq/firewall-ports), so prepare for a relayed path without widening node UDP egress. Inspect the selected Pod's actual NetworkPolicy/DNS/443 path during the scoped network check. If it cannot reach the provider, stop and review an exact egress diff; do not automatically change security groups, CNI policy or routing. No connectivity/latency claim is made yet.

## Pinned preparation inputs

Official metadata read on October 22 selects Tailscale **1.104.2**. The official GitHub Action `v4` ref resolves to `99a8333667fff04fdd6cffb46dfd409f8329a7bf`; use that immutable source, not a moving tag. Official Linux tarball SHA-256 values are:

| Architecture | Archive | SHA-256 |
| --- | --- | --- |
| amd64 | `tailscale_1.104.2_amd64.tgz` | `512f613ed7d04fc7282f7dc5bd76aa105aae28168fbb9357eb749ebcbc29f0ae` |
| arm64 | `tailscale_1.104.2_arm64.tgz` | `5776aaa901b5ef1916e66be5bb54b9f481cd399c9c28db123a8cab620efa237b` |

These identify the [official stable packages](https://pkgs.tailscale.com/stable/), not downloaded/executed binaries. Verify downloaded bytes and review packaging before installing. The Mac installer additionally needs its official signature/identity verified. No installer has run.

The two proposed raw TCP settings are `tailscale serve --tcp=5443 tcp://127.0.0.1:15443` and `tailscale serve --tcp=5444 tcp://127.0.0.1:15444`, each in an owned foreground session after access review. Do not use background persistence, TLS termination or PROXY headers. Disable only those exact owned mappings after the approved window; preserve any previous Serve configuration. [Command semantics](https://tailscale.com/docs/reference/tailscale-cli/serve).

## Access and key scope

The [policy example](../deploy/holder/tailnet-policy.example.json) proposes only publisher → operator:5443 and runner → operator:5444, with cross-port/database/SSH/API rejection tests. These are provider-side tests to run before saving; local JSON parsing does not prove the provider accepted or enforced them. Review the complete existing policy and device list first. An existing allow-all rule would defeat the restriction. Do not blindly replace another network's policy.

Use a dedicated personal network when practical. Exactly one selected Mac receives the operator tag. Tag ownership remains administrative. The [GitHub integration](https://tailscale.com/docs/integrations/github/github-action) supports ephemeral nodes; prepare an OAuth client restricted to auth-key creation for the publisher tag, with its client ID/secret stored in the private repository's protected settings. Pin action source and client version/digests before installing the dedicated manual workflow. Do not add credentials or access to normal verification/publishing jobs.

The runner receives a separate short-lived, single-use, ephemeral key limited to its tag, mounted privately into the reviewed holder. Use the provider's secure file input rather than putting key material in command arguments or logs. No raw key, OAuth secret, device identity, actual private IP or CA private key belongs in Git or chat. Purpose-token and original AWS credentials retain their existing separate paths.

## Installation and verification order

1. Owner creates/signs into the personal account and installs the Mac client from the official source. Keep login codes private. No client was found in the checked local command/app locations.
2. Read and retain the current network policy/Serve configuration privately. Prepare the exact policy diff, selected Mac/tag/IP and pinned versions. Review the scopes before applying network access or installing cloud holders.
3. Configure only the two raw TCP forwarders to the loopback listeners. Do not enable public exposure. The original operator must still be built from the canonical catalog guard and retained original journals.
4. Verify provider policy tests and fresh allowed/denied TCP paths from the exact selected nodes. Use a temporary no-credential TLS diagnostic first; networking success is not an AWS holder pass. Remove only that owned diagnostic when finished.
5. Review the dedicated workflow, restricted holder image/Pod/projection, necessary TokenReview/named reads and original role trust. Then request/execute the exact approved live installation and issuer/probe scope.
6. Keep both holders alive through original-session comparisons. Preserve unknown dispatches and original histories. Stop only owned route processes/port forwarders after the reviewed window; do not globally reset Serve, delete unrelated devices, revoke shared credentials or tear down the project.

## Cost boundary

The [current Personal plan](https://tailscale.com/pricing) lists $0, up to six users, fifty tagged resources initially and 1,000 ephemeral-resource minutes/month. Confirm the actual account plan and remaining allowance before use; no paid upgrade is proposed. Two fifteen-minute holders are approximately thirty resource-minutes per window, excluding setup/overlap and other usage. Existing AWS resources and outbound traffic can still consume AWS credit. This proposal creates no AWS VPN, bastion, load balancer or NAT resource.

Screenshots/video remain deferred until implementation is ready, with a fresh explicit reminder required. Final shared teardown remains unapproved.
