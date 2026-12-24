# Pi 400 access for authorized agents

This guide explains the current SSH arrangement for agents that are explicitly authorized to work on the live cyberdeck Pi. The public repository contains no SSH private key, Pi password, Wi-Fi credentials, or host trust database. A GitHub checkout alone does not grant device access.

## Requirements

An agent needs all of the following:

1. A trusted local runtime with network reachability to the Pi (same LAN or an owner-approved VPN/forwarding path).
2. The owner-provisioned SSH private key in the trusted workspace, outside this repository.
3. The matching known-host entry, previously verified against the Pi through a trusted channel.
4. The current Pi LAN address or a working owner-configured SSH alias.

Cloud agents normally do not meet these requirements. Do not upload the private key to GitHub, paste it into chat, place it in an agent prompt, or copy it to an untrusted machine. Public source access is separate from live device access.

## Current local setup

The current Windows workspace keeps the key and host database in the sibling `work/ssh/` directory, not in this repository:

- Private key: `work/ssh/cyberdeck_pi400_ed25519`
- Known hosts: `work/ssh/known_hosts`
- Pi account: `z`
- Current Pi AP address: `10.42.0.1` (reachable while connected to CyberdeckLab)
- Trusted host-key alias: `192.168.1.234` (the known-host record was established at this address before the uplink changed; SSH verified the same key at `10.42.0.1`)

From the repository root in PowerShell:

```powershell
$PiHost = "10.42.0.1"
$HostKeyAlias = "192.168.1.234"
$PiUser = "z"
$WorkspaceWork = Split-Path -Parent (Get-Location)
$KeyPath = Join-Path $WorkspaceWork "ssh\cyberdeck_pi400_ed25519"
$KnownHostsPath = Join-Path $WorkspaceWork "ssh\known_hosts"

ssh -i $KeyPath `
  -o BatchMode=yes `
  -o StrictHostKeyChecking=yes `
  -o HostKeyAlias=$HostKeyAlias `
  -o UserKnownHostsFile=$KnownHostsPath `
  "$PiUser@$PiHost" "hostname; id; nmcli -f NAME,DEVICE connection show --active"
```

Use the known-host database with strict checking. If SSH reports a changed or unknown host key, stop and verify the Pi's fingerprint locally with the owner before changing the database. Do not work around the warning by disabling host-key checking.

## Privileged commands and security debt

Normal SSH login is as `z`; direct root SSH login is not enabled. The current host has `/etc/sudoers.d/90-cyberdeck-automation`, which grants `z` passwordless full sudo. This is a documented security debt: anyone who obtains the corresponding private key can become root on the Pi.

- Prefer read-only commands and the narrow control-center API when possible.
- For an authorized command requiring privilege, use `sudo -n <command>` so it fails instead of prompting or hanging.
- Do not add broader sudoers or Polkit permissions without a specific need and an explicit journal entry.
- Keep the web service running as `cyberdeck-control`; do not copy the SSH account's sudo access into it.
- The owner can revoke this automation access by removing `/etc/sudoers.d/90-cyberdeck-automation` and the matching `codex-cyberdeck-pi400` key line from `/home/z/.ssh/authorized_keys`.

## If access is unavailable

Do not create a new key or change the Pi's SSH configuration autonomously. Ask the owner to confirm the Pi's current LAN address and provision a dedicated key through a trusted local path. Confirm the matching host fingerprint before connecting. If only a cloud agent is available, it can review and change repository files, but it cannot operate the live Pi unless the owner separately provides a secure, approved connectivity path.

## Access checklist

- [ ] Agent is explicitly authorized for live-device work.
- [ ] Runtime is local/trusted and can route to the Pi.
- [ ] Private key exists outside Git and has appropriate filesystem access controls.
- [ ] Host key is already trusted or independently verified.
- [ ] Pi address is current.
- [ ] Work is scoped to the requested task and changes are recorded in `docs/BUILD_JOURNAL.md`.
