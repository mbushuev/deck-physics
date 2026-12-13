# Installation

Deck Physics bundles compatibility components and configures how Steam starts your installed games. Setup reuses verified NVIDIA PhysX files or obtains them from NVIDIA on the Deck. See [how games launch](compatibility/README.md#how-games-launch) for the components used at runtime.

## Requirements

- Steam Deck running SteamOS with its built-in Steam client and a copy of a game from the [tested compatibility list](compatibility/README.md).
- **Valve Proton 11.0** and **Steam Linux Runtime 4** for GPU physics. Let Steam finish installing both. **Enable in Steam** can select a compatible Proton 11 build for a detected game. The packaged bridge matches the Wine binaries in the 11.0-2e build. See [Proton updates](#proton-updates) for how Deck Physics handles newer builds.
- Desktop Mode and your regular user account for setup. The installer uses Python 3.11 or later, GTK 3 with PyGObject, Bubblewrap with read-only overlay support, 7-Zip, KDialog, and Zenity. The optional FPS counter uses MangoHud.

## Proton updates

Deck Physics checks the selected Wine binaries at every launch. When Wine matches the packaged GPU bridge, Deck Physics uses the Steam-selected compatibility tool. If Steam has updated Wine, Deck Physics looks for a compatible complete Proton installation in the Steam libraries or an existing Steam depot download. It can use that installation for this game session while Steam keeps the selected tool and its files in place.

The packaged GPU bridge currently matches Wine from Valve Proton 11.0-2e. When no compatible installation is present, the game starts with the tool selected in Steam and standard settings. Deck Physics records the chosen path or the reason for the standard launch in the installation's per-game launch log. GPU physics and Deck Physics patches require a compatible Wine installation.

## Get the installer

Setup uses a single installer `.tar.gz`. Get it from the [latest GitHub release](https://github.com/mbushuev/deck-physics/releases/latest/download/DeckPhysics-Installer.tar.gz). For a development build, sign in to GitHub and open **Actions → Build installer**. Open a successful run with available artifacts, download `DeckPhysics-Proton11-<version>`, and extract the ZIP to get the installer `.tar.gz`.

## Install and launch

1. Close the game you want to set up. In Desktop Mode, extract the installer `.tar.gz` and run `Install.sh` from the extracted folder. From Konsole in that folder, run `./Install.sh`.
2. Choose **Download Package** to download the official **NVIDIA PhysX 9.23.1019** package (about 29 MB). The prompt shows the destination, and the progress window shows the download and SHA-256 verification. Setup reuses a verified local copy when available.
3. The top of the setup window shows the package status and the path to the verified copy. Use **Check package** to verify it again or **Download package** when a verified copy is missing. The **Supported games** list shows every available profile and marks installations found in the Steam library. Select a game to review its **Launch options** and **Patches**. **Skip intro videos** and **Show FPS counter** start enabled on first setup. New patches start unchecked. Click **Set Up Game** to apply the settings and patches for the selected game.
4. Setup checks for the package if the selected game or patch needs NVIDIA files that are missing. Review the license prompt when shown. If you chose **Skip Package**, setup leaves out the parts that still need it.
5. For a detected Steam game, use **Enable in Steam** to apply the selected profile, choose Proton, and save the launch command. For manual setup, copy the command from **Set Up Game**, including `%command%`, into **Launch Options** for the game or shortcut.
6. Launch the game from Steam in Desktop Mode or Gaming Mode. Set **PhysX High** in the game to match the reference tests. Use Steam's performance menu to control its overlay and frame limit. The installer's **Show FPS counter** controls the MangoHud overlay requested by Deck Physics.

All profiles share the NVIDIA package cache at `$XDG_CACHE_HOME/deck-physics/nvidia`
or `~/.cache/deck-physics/nvidia` when `XDG_CACHE_HOME` is unset. Setup reuses
verified packages across games. It retries interrupted transfers and keeps
unfinished downloads in the cache so the next attempt can resume. It
checks the package size and SHA-256 before using a download.
**Open NVIDIA cache** opens that folder in the file manager.
**Open downloaded patches** opens the separate folder for patch archives.
After cleaning either folder, use **Check package** or **Refresh patches**
to see which files are still available.

For Alice, **Frame rate** offers **Game default** (about 30 FPS), **60 FPS**, **90 FPS**, and **Uncapped**. The setting applies at launch. VSync and the Steam frame limit still apply.

Run `Install.sh` again to set up another game or change a game’s settings. Choose **Restore Steam launch** to undo an automatic setup. For manual setup, restore your previous launch options.

## Launch directly from Deck Physics

Select a detected Steam game or browse to a supported game's folder or executable.
**Play** applies the selected profile and starts the game. A manually
selected executable uses its own Proton prefix. For Arkham Asylum,
**Play with settings** offers a session resolution and display mode.
**Run benchmark** starts the built-in Max_A1 camera with the selected
profile and the game's current PhysX setting. For Arkham City it starts the built-in benchmark with the installed profile. For Borderlands 2, **Run benchmark** starts the built-in benchmark map with the selected profile and PhysX High.

For a detected Steam game, **Enable in Steam** checks for Valve Proton 11.0,
Steam Linux Runtime 4, and compatibility with the chosen profile. Setup prefers
Valve Proton 11.0 and can use a compatible Proton Experimental build based on
Proton 11. It selects the tool for that game and adds the Deck Physics launch command. If Steam is open,
setup asks before closing and reopening the client. **Restore Steam launch**
returns the previous launch options and Proton selection. If you changed either
setting in Steam after setup, review it there before restoring. A game enabled
in Steam uses the Steam client when launched with **Play**.

## Set up a manual copy

1. Select its title under **Supported games**. Enter the full path to the game's Windows executable or choose it with **Browse…**. Choose a copy you trust. Compatibility depends on the selected game version. Click **Set Up Game**.
2. In Steam, add the same `.exe` as a **Non-Steam Game**. In the shortcut's **Compatibility** settings, force **Proton 11.0**, then paste the shared launch command into its **Launch Options**.

Each manual executable gets a separate Proton prefix for Deck Physics. Saves stored in an existing Steam or Non-Steam prefix remain in that prefix. Select the detected Steam executable or choose **Use Steam copy** to use the existing Steam installation and prefix.

## Optional game patches

The installer includes the six-CU graphics mask and blocking GPU waits for the supported profiles. For Borderlands 2, select **Borderlands 2 Physics Performance** on its own to use the [tested benchmark configuration](compatibility/borderlands-2.md).

- **Six-CU graphics mask** limits graphics shaders to six compute units. Physics compute can still use all eight.
- **Blocking GPU waits** lets the CPU sleep while waiting for GPU work, which can reduce power draw.

### Download patches

Select a game and click **Download patches** to fetch its patch set from the
[Deck Physics patch repository](https://github.com/mbushuev/deck-physics-patches).
Setup verifies the archives and saves them in its local patch cache. They appear
in the selected game's patch list. Choose the patches you want and click
**Set Up Game** to apply them. Downloading them again refreshes the set for that
game. Existing selections survive when the archive is unchanged.

To update the Arkham profiles, download patches again for each game. If an older local copy is selected, click **Use downloaded copy**. The [shared runtime](shared-bridge.md) is in the installer. The [City profile](compatibility/batman-arkham-city-goty.md) runs on its own and keeps all GPU compute units available.

For Arkham Asylum GOTY, selecting **Batman Physics Performance** downloads its own
verified bridge during **Set Up Game**. This additional download is cached.
See the [Batman profile](compatibility/batman-arkham-asylum-goty.md#batman-physics-performance)
for required patches and files.

### Add your own patches

Copy the game folder into `patches/` beside `Install.sh` and keep each patch archive zipped. The installer matches patches by Steam App ID.

```text
Install.sh
patches/
  batman-arkham-asylum-goty/
    gpu-mask.deckphysx.zip
    blocking-wait.deckphysx.zip
  alice-madness-returns/
    gpu-mask.deckphysx.zip
    blocking-wait.deckphysx.zip
```

Use **Search games** to find a game and select a patch row to see its details and dependencies. Use **Refresh patches** after copying, updating, or removing files while setup is open. It rescans the local folder and keeps selections for unchanged archives. New and changed archives start unchecked. If the same game and patch ID have two different archives, Setup shows the downloaded copy first. Select the patch row and choose **Use local copy** to try the archive next to the installer. Choose **Use downloaded copy** to switch back. Review the new copy and enable it again. Setup remembers an installed local copy while its SHA-256 stays the same. Select files you trust, since enabled patches can run code during setup or launch. See the [package format](build.md#game-patch-format) to make a patch.
