# Game PC control

*English · [Nederlands](gamepc.nl.md)*

**Home → Game PC control** manages the Windows game PC from ModLab over **OpenSSH**, with a fixed set of actions:

- **Status**: Windows version, up since, free memory and disk space, which game is running, pending Windows Update restart.
- **Processes**: the biggest processes; close one (system processes are protected).
- **Force-close game**: closes the games the agent knows (Forza Horizon 6, AC Valhalla, GTA) in one click.
- **Restart game PC**: Windows restarts after 15 seconds; *Cancel restart* stops it.
- **Logs**: the end of game logs (`*.log` in the game folders you give the installer, Forza Horizon 6 start reports)
  and the errors in the Windows Application and System event logs.
- **Crash dumps**: minidumps of the game and of Windows; *Fetch* copies one to the ModLab server (newest 5 kept)
  to download and open in WinDbg.
- **History**: every action, with result.

There is **no free shell**: ModLab cannot run any other command on the game PC.

## How it is locked down

| Layer | What it does |
| --- | --- |
| Key | ModLab makes its own ed25519 key (`data/gamepc/id_ed25519`, never leaves the server). |
| `authorized_keys` | `from="<ModLab>",restrict,command="…modlab-gamepc.ps1"`: the key only works from ModLab's address, without forwarding or terminal, and whatever is sent, Windows starts the agent script and nothing else. |
| Agent | `C:\ProgramData\ModLab\gamepc\modlab-gamepc.ps1` knows only the actions above and checks every argument. Logs and dumps are chosen by id, never by path. Only administrators can change it. |
| `sshd_config` | Keys only (no passwords), `AllowUsers <user>@<ModLab>`, no forwarding. |
| Firewall | One rule *ModLab SSH*: port 22 only from ModLab's address. The general OpenSSH rule is turned off. |
| Host key | ModLab pins the game PC's host key on the first connection and refuses a different one until you click *Forget*. |

## Set up (once)

1. In ModLab, fill in the game PC's **address**, the **Windows user** you play as, and the **ModLab server address**:
   the IP address ModLab reaches the game PC from (with Docker: the address of the host). Click **Save**. These can
   also go in `.env`: `MODLAB_GAMEPC_HOST`, `MODLAB_GAMEPC_USER`, `MODLAB_GAMEPC_PORT`, `MODLAB_GAMEPC_ALLOW_FROM`.
2. Click **Install script (zip)** and copy the `modlab-gamepc` folder to the game PC.
3. Double-click **`install-gamepc.bat`**. Windows asks for administrator rights. The script:
   - uses the OpenSSH server if there is one, otherwise downloads the latest **Win32-OpenSSH MSI** from
     [github.com/PowerShell/Win32-OpenSSH](https://github.com/PowerShell/Win32-OpenSSH/releases) and installs only the
     server part. The MSI must have a valid Microsoft signature (and match the sha256 GitHub lists). No Windows
     optional features are needed, so it also works on a stripped-down Windows. No internet on the game PC? Download
     the MSI yourself and run `install-gamepc.ps1 -Msi <file>`;
   - installs the agent, the key, the sshd settings and the firewall rule (see above);
   - prints the **host key fingerprint** at the end.
4. Back in ModLab, click **Test connection** and check that the fingerprint matches.

Run the script again at any time (for example after a ModLab update says the agent is outdated): it replaces its own
earlier settings. Extra game folders for logs: `install-gamepc.ps1 -GameDir "D:\Games\Forza Horizon 6"`. The list
of games and folders is in `C:\ProgramData\ModLab\gamepc\config.json`.

Note: the script turns **password logins for SSH off** on that PC. If you use SSH on the game PC for anything else,
use keys for it too.

## Remove

Double-click `uninstall-gamepc.bat`: it removes ModLab's key, the agent, the sshd block and the firewall rule.
OpenSSH itself stays installed (`uninstall-gamepc.ps1 -StopSshd` also stops it; remove it under *Settings → Apps*).
