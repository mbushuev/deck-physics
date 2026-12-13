# Batman: Arkham Asylum GOTY

Steam App ID **35140**. Startup verified on Steam Deck OLED with Valve Proton 11.0-2e. [Test environment](README.md)

## Reference performance

The built-in benchmark ran with PhysX High at 1280×787 on AC power, with automatic GPU clocks and frame limits disabled for the scored 80 seconds.

| Test configuration | Average FPS | Final five seconds | 99th-percentile frame time |
| --- | ---: | ---: | ---: |
| Default graphics scheduling | 71.25 | 55.0 FPS | 21.49 ms |
| Six-CU graphics mask | 82.63 | 71.4 FPS | 18.56 ms |

Both runs used the same bridge and PhysX runtime. Campaign performance varies by scene and frame-limit settings.

## Battery performance

The bundled **Blocking GPU waits** patch lets CPU threads sleep while waiting for GPU work. Enable it under [Patches](../installation.md#optional-game-patches).

## Profile details

- Starts the original game executable in Valve Proton using the [shared launch setup](README.md#how-games-launch).
- Uses PhysX from the game's Proton prefix. Setup checks for the runtime from the official NVIDIA package only when a selected patch requires it. The reference benchmarks used PhysX 2.8.1.58.
- The installer includes the [Six-CU graphics mask](../installation.md#optional-game-patches) as a separate option.

## Batman Physics Performance

Requires Deck Physics 0.3.1 or later and the Steam GOTY build. Select Batman and
click **Download patches**. Enable **Batman Physics Performance** and all the
dependencies listed in its details, including the **Six-CU graphics mask**.
Clear **APEX Profiling Guard** and **Blocking GPU waits** if either is selected.
Click **Set Up Game**, launch the game, and select **PhysX High**.

With 0.5.0, refresh the patch download to use the [shared bridge](../shared-bridge.md). Asylum uses four workers and 64 registered texture states. It keeps background cleanup off by default. With PhysX High the Scarecrow wall sequence averaged 54.64 FPS cold and 55.29 FPS warm in development runs. This scene is separate from the built-in benchmark.

Setup also caches the fallback bridge from the
[Batman branch of ZLUDA Wine](https://github.com/mbushuev/zluda-wine/tree/batman-asylum).
It generates the GPU modules from the local game and reuses the shared NVIDIA
cache for any required runtime files.
