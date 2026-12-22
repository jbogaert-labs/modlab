# Windows & SMB

*English · [Nederlands](windows.nl.md)*

## Docker Desktop (WSL 2)

ModLab runs in Docker. On Windows that means **Docker Desktop with WSL 2**. The Windows one-liner offers
`winget install -e --id Docker.DockerDesktop`; restart if Windows asks, start Docker Desktop once, wait for
"Engine running" and run the one-liner again.

## Windows: share the game folder over SMB

ModLab reads and writes the game files through an SMB share on the game PC. This works whether ModLab runs on the game
PC itself or on another machine.

1. **Create a local user** for ModLab: Settings → Accounts → Other users → *Add account* → "I don't have this person's
   sign-in information" → *Add a user without a Microsoft account*. For example `modlab`, with a strong password.
2. Right-click the folder that contains your game (for example `D:\Games`) → **Properties** → **Sharing** tab →
   **Advanced Sharing…**
3. Tick **Share this folder** and use the share name `Mods`.
4. **Permissions** → remove *Everyone* → **Add…** → `modlab` → tick **Change** and **Read** → OK.
5. **Security** tab → **Edit…** → **Add…** → `modlab` → allow **Modify** → OK.
6. Your share is now `\\GAME-PC\Mods`, where `GAME-PC` is the computer name (Settings → System → About) or its IP
   address. If ModLab runs on another machine, allow *File and Printer Sharing* in the Windows firewall for your
   private network.

Do **not** share a whole drive (`C:\`) and do not use an administrator account for the share. Whoever can use a
ModLab session can write everything the share user can write; with a whole drive and an administrator account that
includes start-up folders and scheduled tasks, which is full control of the PC. ModLab shows a warning when the share
root contains `Windows` and `Users`. Writing into the game folder itself always means code at the next game start
(that is how mods work), so keep the ModLab login strong.

## Connect the share in ModLab

After the first sign-in the start page opens the window **Shared folder on the game PC (SMB)** by itself. Later you
open it with **Set up** or **Change** on the start page.

1. **Game PC**: `GAME-PC` (the computer name or IP address). **Share**: `Mods`.
2. **User** and **Password**: the local user from step 1 above.
3. Click **Connect and find games**. ModLab tests the connection and looks for Forza Horizon 6 and the GTA Trilogy, up to
   three folders deep.
4. Pick the folder of each game and click **Save**. For FH6 that is the folder with `forzahorizon6.exe` and `media`;
   ModLab then reads the car list right away.

All tools use this one setting, and make a backup on the game PC before they write anything. The same
settings are in **FH6 Audio → More → Connection to the gaming PC**, with the extra choice *Local folder* for a game folder mounted under `/data`.

## What the game folder needs

| For | In the folder with `forzahorizon6.exe` | Where it comes from |
|---|---|---|
| Engine sounds, car zips and other zip mods | the mod loader `wevtapi.dll` and its list `zipmanifest.user.xml` | included in the [RevoluSound Team Pack](https://www.nexusmods.com/forzahorizon6/mods/56) on Nexus Mods; ModLab does not include it |
| ReShade presets | ReShade | [reshade.me](https://reshade.me) |
| FH6 Menu | ReShade **with full add-on support** | the FH6 Menu page can install it |

The mod loader only loads zips that are in `zipmanifest.user.xml`. ModLab adds its own zips to that list. The page
*Mod manager & health check* finds lines that do not match.

**Play offline with mods.** The anti-cheat of Forza Horizon 6 detects prohibited software and leads to warnings,
suspensions and permanent bans ([Forza anti-cheat update](https://forza.net/news/forza-horizon-6-anti-cheat-update)).
It does not say which mods count.

## FH6 telemetry

In FH6: Settings → HUD and Gameplay → Data Out = On, IP = the machine running ModLab, port 5685 (UDP).

## Local AI (optional)

The AI assistant can use Ollama on your own Windows PC, with the GPU through WSL. ModLab finds Ollama on the same
machine at `http://host.docker.internal:11434` (set in `.env` as `MODLAB_OLLAMA_URL`, also changeable on the AI page).

Better **not while gaming**: the game and the AI share the same VRAM, which makes the game stutter or crash and the AI
slow. Click **⏸ Pause AI (gaming)** on the AI page before you start a game; queued AI tasks wait until you resume.
A cloud API (Anthropic or OpenAI-compatible) needs no GPU at all.
