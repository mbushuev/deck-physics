# Batman: Arkham City GOTY Edition

The Arkham City profile targets Steam App ID **200260** and the verified 32-bit GOTY build. In Deck Physics Setup, select the game, click **Download patches**, enable **Arkham City Physics Performance** by itself, and click **Set Up Game**. Use **Enable in Steam** or apply the launch option from Setup. Select compatible Valve Proton in Steam and set **PhysX** to **High** in the game. The reference runs used Valve Proton 11.0-3. **Run benchmark** starts the built-in route using the same installed profile.

## Patch contents

The single patch combines the four PhysX workers, parallel cloth and particle preparation, SIMD radial force and vertex-color packing, background cleanup of unused textures and blocking GPU waits. It keeps automatic GPU clocks and all compute units. The optional startup-video and FPS-counter settings remain available in Setup.

Setup reuses the cached official NVIDIA PhysX 9.23.1019 package and installs its runtime in the game’s Proton prefix when needed. It also uses the verified bridge bundled with Deck Physics. The patch contains deltas. Setup verifies the inputs and generates the game-specific modules locally. The launcher mounts them read-only for the game session.

## Steam Deck OLED checks

These are unprofiled Deck Physics installer runs on the same built-in route in Desktop Mode, at 1280 × 800, PhysX High, four workers, automatic GPU clocks, VSync off and all effects.

| Installed profile | Whole benchmark | Debris corridor | Corridor p99 |
| --- | ---: | ---: | ---: |
| Shared bridge, empty GPU cache | 59 FPS | 42.57 FPS | 30.72 ms |
| Shared bridge, warm GPU cache | 59 FPS | 42.98 FPS | 30.04 ms |

These development runs used Valve Proton 11.0-3. The corridor covers the same six seconds after the camera cut. Frame rates still drop below 45 FPS. Leave the separate **Six-CU graphics mask** and **Blocking GPU waits** patches off.

See [Shared bridge profiles](../shared-bridge.md) for settings, branches and cache handling.
