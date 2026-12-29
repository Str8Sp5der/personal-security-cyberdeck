# Home-network VPN plan

Status: **plan, not built**. Nothing was installed, no interface, route, sysctl, or firewall rule was changed on the Pi. Every Pi-side fact below was checked with read-only SSH commands on 2026-12-27 (see [Verification record](#verification-record)). Build order is at the end.

This answers the idea captured in journal [[BUILD_JOURNAL#Entry 32 — Remote home-network VPN idea captured|entry 32]] (remote home-network VPN) and item 7 of the handoff list: while the deck is running, a client on CyberdeckLab should also be able to reach devices on the owner's home LAN (192.168.1.0/24), without giving up the existing uplink-LAN and internet access.

## Goal and current state

Today the AP is NetworkManager `ipv4.method=shared`. Clients get `10.42.0.x/24`, the Pi at `10.42.0.1` is their gateway and DNS server, and `nm-shared-wlan1` masquerades AP-client traffic out whichever uplink is active. That means:

- AP client -> internet: works (verified, journal [[BUILD_JOURNAL#Entry 29 — AP client internet confirmed|entry 29]]).
- AP client -> active uplink LAN: works, with the Pi as source (verified for the home gateway's DNS service, journal [[BUILD_JOURNAL#Entry 28 — Direct uplink-LAN service check|entry 28]]).
- AP client -> a *different* LAN than the current uplink: no path. At home, an AP client reaches home devices only because home happens to be the uplink. Away from home it reaches the hotspot/school LAN, not home.

That last gap is the requirement. Note it is narrower than "VPN from anywhere": the plan below keeps the deck's own AP model and adds one tunnel from the Pi back to the home LAN.

## Verified Pi facts (2026-12-27)

| Check | Result |
| --- | --- |
| `wg --version` | `command not found` — WireGuard tools not installed |
| `apt-cache policy wireguard wireguard-tools` | both `Installed: (none)`, `Candidate: 1.0.20210914-3` (Debian trixie main, arm64) |
| `apt-get install -s wireguard` | 2 new packages (`wireguard`, `wireguard-tools`), 0 upgraded, 0 removed |
| `apt-cache search wireguard` | `wireguard-go` and `golang-golang.zx2c4-wireguard-dev` also available |
| Kernel module present | `/lib/modules/6.18.65+rpt-rpi-v8/kernel/drivers/net/wireguard/wireguard.ko.xz` exists; `modprobe -n -v wireguard` resolves to it plus `libchacha20poly1305`, `libcurve25519`, `libpoly1305`, `udp_tunnel` |
| Kernel / OS | `6.18.65+rpt-rpi-v8`, Debian GNU/Linux 13 (trixie) |
| `ip_forward` | `1` (already enabled) |
| Default route | `default via 192.168.1.254 dev wlan0 proto dhcp src 192.168.1.159 metric 601` |
| Addresses | `wlan0 192.168.1.159/24`, `wlan1 10.42.0.1/24`, `eth0` down, `lo` |
| Active connections | `cyberdeck-ap` on `wlan1`, `netplan-wlan0-SARI FAMILY` on `wlan0` |
| Saved profiles | `cyberdeck-ap`, `netplan-wlan0-SARI FAMILY`, `netplan-eth0`, `uplink-fe23a679` (SSID `iPhone`, `ipv4.method=auto`, autoconnect yes) |
| `nft list table ip nm-shared-wlan1` | `nat_postrouting`: `ip saddr 10.42.0.0/24 ip daddr != 10.42.0.0/24 masquerade`; `filter_forward` policy `accept` with wlan1 in/out rules |
| Listening TCP | `10.42.0.1:8080` (python3 control center), `0.0.0.0:22` (sshd), `0.0.0.0:111` (rpcbind), `10.42.0.1:53` (dnsmasq) |
| Memory | 3795 MB total, 470 MB used, 3324 MB available |
| DNS on the Pi | `search attlocal.net`, `nameserver 192.168.1.254` |
| VNC / remote desktop units | none matched `vnc|wayvnc|websock|rdesktop` |

The module tree check is the important one: WireGuard is in-tree for this kernel, so installing the userspace tools needs no DKMS build, no matching kernel headers, and no reboot.

## Options

### A. Pi as WireGuard server for home reach, AP clients as peers

The Pi runs `wg0`. Each device that needs home access (phone, Retroid, the review laptop) is a peer with its own key and its own address in a separate `/24` (for example `10.43.0.0/24`). The Pi forwards between `wlan1` (10.42.0.0/24) and `wg0` (10.43.0.0/24) and reaches home directly because it is already on the home LAN.

- Cost on the Pi: one `wg` interface, a handful of nftables forward rules. Peers are added by config file, not by daemon.
- Cost on the client: one WireGuard profile. Phone and Retroid both have working WireGuard apps.
- Reach: any home-LAN device that will accept the connection, addressed by its real home IP.
- Independence from uplink: none needed for the home direction. A tunnel peer only needs a route to the Pi, and the Pi is the gateway the client is already talking to. This is the key property — it works identically at home, at school, and on the phone hotspot.
- Weakness: the tunnel is Pi-to-client, so it does not help a device that is not associated with the AP. Every client must be on CyberdeckLab (or on a later WG-only interface) to use it.

### B. Pi as WireGuard client to a home server

The natural shape for "reach home from anywhere", but the owner has no home server. Options and why each is weak:

- **Home server on the LAN**: does not exist. Adding one contradicts the "Pi is the lab" premise and needs always-on power plus its own home-LAN exposure.
- **Home router as WG server**: unknown. The gateway is an AT&T router (`192.168.1.254`, search domain `attlocal.net`). Consumer/ISP gateways usually expose no WireGuard server; some ISP firmware has no VPN server at all. Open question O-1.
- **Home-side Pi or another always-on device**: same objection as the server option.
- **Reverse tunnel / hole punch (Tailscale, ngrok, self-hosted rendezvous)**: adds a third-party coordination service or a public VPS, plus keepalives and NAT-traversal state. Tailscale is also the one option here that breaks the "no dependencies, no long-running services without a concrete need" rule, and it forwards traffic through a coordination plane. It is the best answer if the requirement later becomes "reach the deck from anywhere on the internet", which is a *different* requirement from the one stated.

Verdict: B is the right shape only after a home endpoint exists. It is not the plan.

### C. Both: Pi as WG server now, optional home client later

A and B are not mutually exclusive and B is a strict addition (a second `[Peer]` in the same config with `Endpoint` set). Plan A now; leave room for B. No design work is wasted.

### D. Pi as WG server for *uplink* clients too (reach the deck from anywhere)

Different goal, listed for honesty: put `wg listen-port` on an interface reachable from the internet and forward UDP at the home router. Requires a public address or working CGNAT escape, plus a router port forward — the AT&T router is the unknown again. Not in scope. Note that the requirement as stated ("while connected to the CyberdeckLab AP") does not need it.

## Recommended plan: A

Topology:

```text
phone / Retroid  ---- CyberdeckLab (10.42.0.x) ----+
                                                   |
                                    wlan1  10.42.0.1  Pi 400
                                                   |
                                    wg0    10.43.0.1  (new)
                                                   |
                                    forward wlan1 <-> wg0
                                                   |
       wlan0 192.168.1.159 --- 192.168.1.0/24 home LAN (already the uplink)
```

Home-LAN traffic from a WG peer goes `peer -> wg0 -> Pi -> wlan0 -> home device` and returns by the normal default route, because home-LAN devices already have a route back to `192.168.1.159`. No route advertisement into the home LAN is needed, and no home-side configuration is needed at all. That is why A works from every uplink.

Addresses: use a WG subnet that does not collide with the AP subnet or with common uplink subnets. `10.43.0.0/24` with the Pi at `10.43.0.1`. Do not reuse `10.42.0.0/24` for peers; overlapping the AP subnet would make home-LAN replies ambiguous and would break the existing masquerade rule's `!= 10.42.0.0/24` guard in ways that are annoying to debug.

Uplink-LAN access is preserved because nothing is removed. The `nm-shared-wlan1` table is left alone; the WG rules are added alongside it in a separate table. Peer traffic to the internet still masquerades out `wlan0` under the existing rule (`ip daddr != 10.42.0.0/24` still matches, so WG-peer traffic to the internet is masqueraded too — worth knowing, not a problem).

### Firewall shape (planned, not applied)

Keep it in its own table so NetworkManager's shared table stays untouched and `nft list table ip cyberdeck-vpn` shows exactly what this project added:

```text
table ip cyberdeck-vpn
  chain forward: policy accept   # nm-shared-wlan1 already accepts wlan1; this table only adds wg0
    iifname wg0 oifname { wlan0, wlan1 } accept
    iifname { wlan0, wlan1 } oifname wg0 ct state established,related accept
```

Plus `net.ipv4.ip_forward=1`, already set. Do not add `ip_forward` persistence work until you confirm whether it survives reboot — see O-3. Note that `ip_forward=1` is currently observed live with no `/etc/sysctl.d/` entry setting it (only `98-rpi.conf` and `README.sysctl` exist there), so it may be coming from NetworkManager or the Pi image default. Confirm before relying on it.

One subtlety: home-LAN devices have no route back to `10.43.0.0/24`, so WG-peer source addresses must be rewritten on the way out. Two choices:

1. **Masquerade WG-peer source to `192.168.1.159`** on egress toward the home LAN. Simple, no home-side config, but home devices see all peers as the Pi (same trade-off the AP already accepts).
2. **Add a static route on the AT&T router** (`10.43.0.0/24 via 192.168.1.159`). Cleaner addressing, real per-peer source IPs, but needs router admin access — same unknown as O-1.

Plan for (1) now, document (2) as the upgrade if the router turns out to be manageable. This is the one place where the two options genuinely differ in observable behavior.

### Security notes

- Keys: one keypair per peer plus one server keypair, generated on the Pi with `wg genkey`. Private keys live in `/etc/wireguard/` at mode `0600`, owned by root. `wg0` is a kernel interface, so the running service does not need to read the file after `wg-quick up`; the control center does not need key access at all.
- Nothing in Git. `docs/` gets the config *template* with placeholders (`<SERVER_PRIVATE_KEY>`), never a real key. Add `/etc/wireguard/` to the ignore list only if a config ever lands inside the repo, which it should not.
- Peer addressing: each peer gets its own `AllowedIPs` entry. Do not hand out `0.0.0.0/0` unless a peer should use the tunnel for everything; per-peer `AllowedIPs` is what makes a leaked peer key useless for anything other than that peer's own addresses.
- Listen port: a non-default UDP port on the Pi. WireGuard replies to the source port it sees, so it works behind most NATs without a forward when the Pi is the one initiating. When the Pi is only a server, the home router must forward UDP inbound — see O-2.
- The control center is unaffected: `server.py` keeps binding `10.42.0.1:8080`, no new HTTP route, no Polkit change. `wg` config is root-owned and managed over SSH. This keeps the VPN out of the web service's privilege surface entirely.
- Exposure: `wg0` receives UDP on the Pi. With no port forward on the home router and no public address, the port is only reachable from the home LAN — and only by a peer that already holds a valid key, since WireGuard drops unauthenticated packets without replying. That is a reasonable posture; state it rather than implying a firewall hides it.
- Do not put the tunnel on the uplink-LAN path by accident. If a peer's `AllowedIPs` includes `192.168.1.0/24` while the Pi's own uplink is home, traffic to home LAN devices can take either path. Prefer narrower `AllowedIPs` (specific home devices, or `192.168.1.0/24` accepted deliberately) and check `ip route get` for a sample home address before declaring success.

### Resource impact

- `wireguard` + `wireguard-tools`: 2 packages, nothing upgraded. `wireguard-tools` is the `wg`, `wg-quick`, and `wg genkey` shell/ELF utilities; the `wireguard` package is a metapackage pulling the tools.
- Kernel: `wireguard.ko.xz` plus four small crypto/tunnel modules, already on disk in the running kernel's module tree. Loaded on first use, resident size is a few hundred KB.
- Runtime: WireGuard is a kernel datapath. There is no daemon, no userspace process per peer, no polling. Idle cost is one network interface.
- Memory context: 3324 MB available of 3795 MB, 470 MB used. The control center's `MemoryMax=128M` is untouched.
- CPU: ChaCha20Poly1305 on aarch64 with the Pi 400's Crypto Extension is fast; typical lab traffic (SSH, HTTP, NFC API) is far below any threshold that matters.

This satisfies AGENTS.md rule 3 (no new dependency without documented resource impact) and rule 4 (no broadened Polkit, no new shell surface) with room to spare.

## Step-by-step build plan

Each step states what changes persistently. Steps 1-4 are the minimum useful tunnel; 5-7 make it survive reboot and become reviewable.

1. **Install the tools.** `sudo apt-get install wireguard-tools` (the metapackage `wireguard` adds nothing beyond it). Persistent: two packages on disk. Verify: `wg --version` prints `wg-tools 1.0.20210914`.
2. **Confirm the module loads.** `sudo modprobe wireguard && lsmod | grep wireguard`. Persistent until reboot. Verify: module present, `dmesg` clean. If `modprobe` fails, stop and re-check the kernel/module version match before anything else — that is the single assumption this plan rests on.
3. **Generate keys on the Pi.** Server keypair plus one per peer, into `/etc/wireguard/` at `0600`. Verify: `wg pubkey` round-trips each private key. Keep private keys out of any transcript that gets committed.
4. **Create `wg0` and test one peer.** `/etc/wireguard/wg0.conf` with `Address = 10.43.0.1/24`, `ListenPort = <chosen>`, and one `[Peer]`. Bring up with `sudo wg-quick up wg0`. Verify: `wg show` lists the peer with a recent `latest handshake` after the client connects, and `ping 10.43.0.1` from the peer succeeds. This is the first real check that the whole chain works.
5. **Add forwarding and masquerade for home reach.** nftables table `cyberdeck-vpn` per the shape above, plus masquerade of `10.43.0.0/24` toward `wlan0` if option (1) is chosen. Verify from the peer: `ping 192.168.1.254` succeeds and a known home-LAN service answers. Record the exact `nft` ruleset in the journal.
6. **Make it survive reboot.** `wg-quick@wg0.service` enabled, and a persistent `net.ipv4.ip_forward=1` in `/etc/sysctl.d/` *only if* O-3 shows it is not already persistent. Verify across one reboot: interface up, peer handshake returns, control center still active on `10.42.0.1:8080`, AP still serving clients.
7. **Add the remaining peers and document.** One `[Peer]` block each, distinct `AllowedIPs`. Add the client-side config template to [[VPN]] with placeholders. Update [[ARCHITECTURE]] (new interface, new subnet, new forward table) and `README.md` if setup changes. Record verified vs planned in the journal.

Rollback at any point: `sudo wg-quick down wg0`, `sudo rmmod wireguard`, `sudo apt-get remove wireguard wireguard-tools`, delete `/etc/wireguard/`. Nothing in the AP, dnsmasq, DHCP, or `nm-shared-wlan1` path is touched, so rollback cannot disturb existing uplink-LAN or internet access.

## Open questions

- **O-1 — Does the AT&T router (`192.168.1.254`, `attlocal.net`) expose any management interface, and does it support a static route or a WireGuard server?** Unknown. Decides whether option (2) (real per-peer source IPs) is available, and whether plan D is ever feasible. Needs the owner to look at the router UI.
- **O-2 — Is a UDP port forward needed for the recommended plan?** For plan A the Pi is on the home LAN and peers reach it over the AP, so *no inbound forward is needed at all*. This holds only while the peer is associated with CyberdeckLab. Confirm this explicitly during step 4 rather than assuming, because it is the property that makes the plan work away from home.
- **O-3 — Is `ip_forward=1` persistent across reboot, and where does it come from?** Currently `1` with no `/etc/sysctl.d/` entry. Could be NetworkManager, the Pi image, or a leftover. Check before step 6.
- **O-4 — Which peers, and which home devices matter?** Phone, Retroid, review laptop? Which home targets must be reachable (printer, NAS, a specific service)? Determines `AllowedIPs` width and how many peers to configure.
- **O-5 — Does the Pi's home address stay stable?** `192.168.1.159` came from DHCP. If it changes, the documented route and any router static route go stale. Consider a DHCP reservation on the router (owner action) rather than a Pi-side static address.
- **O-6 — Uplink switching interaction.** The Pi moves between home, `iPhone` hotspot, and school. WG-peer traffic to the internet follows the active uplink; WG-peer traffic to home stays on `wlan0` regardless. Confirm no asymmetric-routing surprise when the uplink is *not* home, since that is the case the feature exists for.
- **O-7 — IPv6.** `wlan0` has a `2600:1700:.../64` address and the AP side is IPv4-only today. Decide explicitly whether `wg0` gets an IPv6 address or stays v4. Silent half-support is worse than a documented "v4 only".

## Verification record

Read-only commands run over authorized SSH as `z` on 2026-12-27, all with `sudo -n` where privilege was needed:

```text
wg --version                                    # command not found
apt-cache policy wireguard wireguard-tools      # candidate 1.0.20210914-3, not installed
apt-get install -s wireguard                    # simulation only; 2 new, 0 removed
apt-cache search wireguard
uname -a
ip -br addr
nmcli -t -f NAME,DEVICE,TYPE connection show --active
nmcli -t -f connection.id,802-11-wireless.ssid,connection.autoconnect,ipv4.method connection show uplink-fe23a679
free -m
sudo -n ss -tlnp
sudo -n modprobe -n -v wireguard                # dry run; -n means no load
ls /lib/modules/6.18.65+rpt-rpi-v8/kernel/drivers/net/wireguard/
cat /proc/sys/net/ipv4/ip_forward
ip route show default; ip route get 192.168.1.254
ls /etc/sysctl.d/; grep -r forward /etc/sysctl.conf /etc/sysctl.d/
sudo -n nft list table ip nm-shared-wlan1
systemctl list-units --all | grep -iE 'vnc|wayvnc|websock|rdesktop'
ps aux | grep dnsmasq
cat /etc/resolv.conf; resolvectl status
grep PRETTY /etc/os-release
```

`modprobe -n` is a dry run and loaded nothing. `apt-get install -s` is a simulation and installed nothing. No package, interface, route, module, sysctl, or firewall rule was added or changed. No tests were run; these are inspections.

Nothing was verified about the WireGuard *data path*, because no tunnel exists yet. Steps 4 and 5 of the build plan are the first real verification.