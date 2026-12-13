# Changelog

## [0.5.0](docs/release-notes/0.5.0.md)

- Add Arkham City GOTY with a one-click benchmark and a downloadable debris and particle performance profile.
- Bundle a shared Arkham bridge and driver. Keep the Asylum rubble cache separate from City background cleanup.
- Select an installed compatible Proton 11 build per Steam game and restore its previous selection on request.
- Let users choose between local and downloaded copies of a patch when their contents differ.

## [0.4.0](docs/release-notes/0.4.0.md)

- Add a Borderlands 2 profile with GPU PhysX High, an FPS counter, startup logo skipping and **Start** or **Escape** to skip the opening cinematic.
- Add a one-click built-in benchmark and the **Borderlands 2 Physics Performance** patch. The patch keeps all eight Deck compute units available for graphics and physics.
- The installed patch averaged **63.34 FPS** in a Steam Deck OLED benchmark run. The slowest second averaged **51 FPS**.

## [0.3.2](docs/release-notes/0.3.2.md)

- Add **Pepper Grinder Smoke** to the optional patches for *Alice: Madness Returns*. Setup builds the opacity texture from the game files and uses DXVK from the selected Proton.
- At the lava checkpoint on Steam Deck OLED with Proton 11.0-3 and PhysX High, dense smoke reached **48.35 FPS**, up from **40.14–41.09 FPS** in two stock runs. The slowest full second rose from **36 to 45 FPS** during sustained fire.

## [0.3.1](docs/release-notes/0.3.1.md)

- Install the optional Batman Physics Performance profile from the patch browser.
- Fetch and verify the profileвЂ™s own bridge only when setting up that patch.

## [0.3.0](docs/release-notes/0.3.0.md)

- Launch detected Steam games and manual installations directly from the setup window.
- Apply or restore Steam launch options from the app.
- Add Batman launch settings and a one-click Max_A1 benchmark.
- Share a verified NVIDIA download cache across games, resume interrupted downloads, and open the cache or patch folder from setup.

## [0.2.0](docs/release-notes/0.2.0.md)

- Check Wine compatibility at launch and keep games playable with Steam's selected tool after a Proton update.
- Add a Mafia II Classic profile with intro skipping, the FPS counter, and optional GPU Clothing. GPU Clothing keeps the accelerated render packing active and supports returning to the main menu.
- Support read-only per-game file replacements that check the installed game version at setup and launch.
- Download and verify patch sets for the selected game from the Deck Physics patch catalog.

## [0.1.0](docs/release-notes/0.1.0.md)

First release with per-game setup, Steam library detection, a manual executable picker, Alice frame rate presets, and optional performance and battery patches.
