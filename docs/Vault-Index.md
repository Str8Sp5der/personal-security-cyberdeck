# Cyberdeck vault index

Start here. This is the navigation hub for the whole project vault; every other page is linked from one of the sections below. Filenames never change, so existing references keep working.

## Read first

- [[HANDOFF]] — current live snapshot and the next-agent priority list
- [[../AGENTS|AGENTS.md]] — agent and contributor instructions (repo root)
- [[BUILD_JOURNAL]] — authoritative history, issue tracker, and learning notes (see the [[BUILD_JOURNAL#Entry index]] inside it)

## System pages

- [[ARCHITECTURE]] — runtime shape, API table, remote-desktop lifecycle, security boundaries, deployment assumptions
- [[PI_ACCESS]] — authorized SSH access to the live Pi and trust boundaries
- [[NFC]] — PN532 board identification, wiring map, and staged software plan
- [[VPN]] — home-network WireGuard plan (plan only; nothing installed yet)

## Reference pages

- [[../README|README.md]] — contributor and project intro (repo root)
- [[../ui/README|ui/README.md]] — frontend request details (ui/)

## Issue tracker

The open issues live in [[BUILD_JOURNAL#Issue tracker]] (I-01 through I-11). Open as of the last pass: [[BUILD_JOURNAL#Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)|I-09]] (ethernet acceptance test), [[BUILD_JOURNAL#Entry 47 — Canonical NFC backend merged, deployed, and verified (NTAG215 write fix + Type 4 rejection)|I-08]] (NFC write path), [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|I-10]] (undervoltage), [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|I-11]] (cgroup split), and [[BUILD_JOURNAL#Entry 10 — Admin access enabled; security debt recorded|I-05]] (passwordless sudo).

## Vault notes

- This is a committed Obsidian-style vault. Open `docs/` as the vault root, or leave the repo as-is and use the wikilinks; both work.
- `.obsidian/` is git-ignored: it holds workspace state, not vault content.
- Heading links use Obsidian's native `[[File#Heading]]` form. GitHub renders the same links as plain text, which is fine.