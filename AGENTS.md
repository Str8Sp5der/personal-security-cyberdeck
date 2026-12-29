# Agent and contributor instructions

This file is the starting point for any human or AI agent working in this repository. Read it before changing code. Then read [[../README|README.md]], [[ARCHITECTURE]], [[PI_ACCESS]], [[HANDOFF]], and the current end of [[BUILD_JOURNAL]].

## Project intent

Build a lightweight, personal Raspberry Pi 400 security lab with an offline-capable private AP, authorized saved Wi-Fi uplinks, a local control center, and later NFC and authorized Wi-Fi experiments. The phone and Retroid Pocket 5 are clients first. Treat any compute offload as a separate future feature with an explicit protocol.

## Live Pi access

For authorized SSH access, read [[PI_ACCESS]]. The repo contains no key or device credentials. Never copy the private key into Git, a prompt, or an untrusted/cloud runtime. Public repository access does not imply live-device authorization.

## Current implementation

- `server.py` is a Python standard-library HTTP server plus NetworkManager D-Bus integration.
- `ui/` is static HTML/CSS/JavaScript with no frontend build step.
- `deploy/` has the systemd unit and Polkit allowlist.
- [[ARCHITECTURE]] describes the runtime, API, and deployment assumptions.
- [[PI_ACCESS]] explains the owner-provisioned local SSH path and access limits.
- [[HANDOFF]] summarizes the latest live state and priority for the next agent.
- [[BUILD_JOURNAL]] is the authoritative project history, decisions, issue tracker, learning notes, and AI-use record.

## Change workflow

1. Check the current branch and worktree before editing. Preserve unrelated changes.
2. Read the relevant backend/UI/API sections and existing journal entries before changing behavior.
3. Keep the service small and compatible with Raspberry Pi OS and its system Python. Avoid adding dependencies or long-running services without a concrete need and documented resource impact.
4. Keep the controller bound to the private AP address. Do not add arbitrary shell access or broaden Polkit permissions without documenting a concrete requirement and narrow action list.
5. Keep credentials, private keys, hashes, local network exports, and device-specific secrets out of Git. `credentials.json` is intentionally ignored; deployment credentials belong in protected `/etc/cyberdeck-control/` on the Pi.
6. Restrict Wi-Fi use to profiles the user explicitly adds and is authorized to use. Wi-Fi and NFC features must target owned equipment or explicitly authorized tests.
7. When behavior or project status changes, update [[BUILD_JOURNAL]]: record what changed, what was directly verified, open issues, skills practiced, and how AI contributed. Do not claim a feature was verified without evidence.
8. Update README or architecture docs when setup, API, security, or component responsibilities change.
9. Do not run tests unless the user asks. When tests or checks are requested, report exactly what ran and what it established. Do not describe an inspection as a test.
10. For a completed, authorized repository change, commit with a descriptive message and push to `origin/main`; report the commit and verification. Do not publish secrets or live device credentials.

## Current limits to preserve in documentation

- Uplink onboarding supports open and WPA-Personal profiles. WPA-Enterprise and captive portals are not implemented.
- Auto mode selects among saved, autoconnect-enabled profiles; it never supplies credentials for unknown secured networks.
- Applying AP settings disconnects clients briefly. A verified rollback timer remains future work.
- The web control center uses HTTP on the private AP. Keep exposure local to that interface and preserve its login, same-origin mutation checks, and limited session behavior.
- Root SSH with passwordless sudo for the `z` account is a separate accepted security debt and is not part of the web service. Keep it recorded until revoked.

## Collaboration expectations

Use small, reviewable commits. Explain hardware assumptions and any Pi-side command that changes persistent state. Prefer documentation and reproducible configuration over undocumented one-off fixes. If an agent cannot verify something on the Pi, mark it unverified and add it to the issue tracker instead of guessing.

## Agent working style

- Run all text transformations and multi-line checks from script files (Python or PowerShell), never inline shell commands. Inline quoting on Windows mangles patterns and the console renders U+2014 em dashes as `-`, so visual greps lie.
- Verify state with codepoint-level checks (`[char]0x2014`, `'{0:X4}' -f [int]$_`) and precomputed counts, not eyeballed output.
- Batch independent reads and checks into one tool-call block; don't serialize single-file inspections.
- The owner wants finished, committed results rather than a menu of options. Hardware-side tasks that need physical presence go on the issue tracker and wait.
- Never commit credentials, private keys, or the SSH key under `work/ssh/`.
