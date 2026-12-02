# Borderlands 2

The profile targets the Windows Steam build (App ID **49520**). On Steam Deck, select Valve Proton in Steam's compatibility properties so Steam installs the Windows depot. In Deck Physics, select **Borderlands 2** and enable **Borderlands 2 Physics Performance** under **Patches**. Click **Set Up Game**. Use **Enable in Steam** once, then use **Play** or **Run benchmark**. Launching the benchmark through Steam uses the same profile as **Play**. **Skip intro videos** controls the startup movies before the main menu. During the new-game cinematic, press **Start** or **Escape** to jump to character selection. Its playback uses the game's installed video decoder. A virtual Xbox controller connected to the Deck skipped the opening with one Start press. The video closed in 0.31 seconds and character selection opened. The FPS overlay can be toggled separately.

## GPU physics

The profile sets PhysX to High and supplies the verified PhysX 2.8.4.10 engine and CUDA runtime from the shared NVIDIA package. The launch overlay uses these files for this game session. The installer checks the cached files before downloading. The launcher preserves the game's template timestamp so Unreal Engine keeps user video settings when it reads the High setting. The performance patch clears inherited compute-unit masks for this launch so graphics and PhysX can use all eight compute units. Choose it on its own. It conflicts with the six-CU graphics mask and blocking GPU waits, which reduced performance in the benchmark.

To check your own launch, open `WillowGame/Logs/Launch.log` in the game's Documents folder inside the Proton prefix. Look for `PhysX GPU Support: ENABLED`. The same log can also describe the primary scene as software because the game uses a separate GPU path for particle and cloth effects.

The in-game Video menu on a copy of the Deck profile displayed **PhysX Effects: High**. On the Steam Deck OLED, the benchmark successfully loaded 17 CUDA modules. GPU timestamps recorded cloth solving, cloth self-collisions, fluid density and fluid collisions with scene geometry. The game also creates a software scene for ordinary rigid bodies.

## Reference benchmark

Tested with the Windows build 9218157, Valve Proton 11.0-3, 1280 × 800, PhysX High, VSync off and automatic GPU clocks. Frame times below come from the same 60 seconds of the moving benchmark, starting ten seconds after the benchmark world became playable. This excludes the menu and loading screens.

| Configuration | Average FPS | 99th-percentile frame time |
| --- | ---: | ---: |
| Valve Proton, High requested, without Deck Physics | 29.02 | 65.07 ms |
| Deck Physics, six-CU graphics mask and blocking GPU waits | 55.75 | 27.82 ms |
| Deck Physics, all eight CUs, blocking GPU waits | 58.08 | 26.65 ms |
| Deck Physics, all eight CUs, default GPU waits | 58.96 | 26.49 ms |

A second comparison used a copy of the actual Steam prefix, including the Microsoft Visual C++ 2010 and DirectX runtimes installed by Steam. The same 1280 × 800 game configuration was used on both sides. The Deck was in Desktop Mode on external power. Frame times were measured at presentation, with the GPU profiler disabled.

| Copy of the Steam prefix | Average FPS | 99th-percentile frame time | Slowest consecutive five seconds* |
| --- | ---: | ---: | ---: |
| Valve Proton, High requested | 29.12 | 65.07 ms | 16.0 FPS |
| Deck Physics, first run | 59.00 | 25.56 ms | 48.0 FPS |
| Deck Physics, repeat | 59.76 | 25.33 ms | 48.2 FPS |

\* The five-second window slides across seconds 5 to 85 of the benchmark. The average and 99th percentile use seconds 10 to 70. A separate GPU trace on the same prefix recorded timed GPU work for cloth and fluid during both slow sections.

Two ordinary launches through the Steam library also completed the benchmark using the installed profile. The game reported `PhysX GPU Support: ENABLED` and the real prefix retained all of the paired test's video settings. A separate observer counted completed X11 presentations in Desktop Mode. The table above measures submissions from the game. The run with the installed patch reached 51 FPS in the slowest second and recorded five frame intervals above 33.33 ms.

| Ordinary Steam launch, automatic clocks | Displayed FPS | 99th-percentile frame time | Slowest observed five seconds |
| --- | ---: | ---: | ---: |
| First run | 60.92 | 24.26 ms | 54.8 FPS |
| Repeat | 61.99 | 22.67 ms | 54.0 FPS |
| Installed performance patch | 63.34 | 21.70 ms | 55.0 FPS |

Three further control runs on the same settings averaged 59.35, 59.59 and 59.62 FPS. In the 59.62 FPS run, the slowest five consecutive seconds of gameplay averaged 47.8 FPS. The target frame time for 60 FPS is 16.67 ms.

The game's own FPS chart reports time for the game thread, render thread and GPU. Around seconds 10 to 15, frames above 20 ms averaged 21.09 ms on the game thread, 19.99 ms on the render thread and 17.37 ms on the GPU. These intervals overlap. Around seconds 42 to 50 the corresponding measurements were 20.75, 19.98 and 17.10 ms.

An additional pair of runs used the same Desktop Mode display observer and a copy of the Steam prefix. Uncapped output averaged 58.39 FPS with a five-second low of 46.8 FPS. The DXVK 60 FPS limiter gave 56.67 FPS with a five-second low of 47.6 FPS. The launcher leaves the frame rate uncapped.

The six-CU profile used by Batman, pixel-shader wave32 and the fluid triangle rejection tested in Alice all finished below the default configuration in their respective comparisons. Changing Proton's synchronization backend from NTSync to FSync gave 59.31 versus 59.59 FPS. The tested game profile uses the default GPU scheduling and the eight compute units available to graphics.

In the uncapped paired submission/display capture, all nine display intervals above 33.33 ms had a game submission interval above 33.33 ms within 25 ms. Near second 12, the game submission gap was 76.0 ms and the display gap was 75.6 ms. A separate synchronization trace recorded a 73.37 ms submission interval at second 12.31. The main thread spent 22.54 ms waiting on a worker completion event. Within that wait, the worker spent 10.62 and 11.16 ms on two downstream events. GPU context synchronization overlapped 9.19 ms of the main wait. These are nested timings. The remaining frame time has multiple possible causes.

A diagnostic run kept the stock 15 W power limit and used the driver's peak clock profile. It reached 62.23 FPS on average, with a 23.30 ms 99th-percentile frame time and a 50.8 FPS five-second low. The same diagnostic through the ordinary Steam library launch averaged 63.52 displayed FPS, with a 21.79 ms 99th-percentile frame time and a five-second low of 54.6 FPS. At automatic clocks the corresponding lows had been 54.8 and 54.0 FPS. Both runs restored automatic clocks on exit. The installer uses automatic clocks.

In the first slow section, two device-buffer clears per frame occupied the PhysX submission thread for 3.19 ms in total. Submitting them asynchronously on the same legacy stream reduced this to 0.03 ms. The required context synchronization then grew from 3.21 to 4.53 ms per frame. All 88 device-buffer comparisons matched the reference. Unprofiled runs with asynchronous clears averaged 60.09 and 59.51 FPS around a 59.98 FPS control. The tested game profile keeps the original bridge behavior.

A launch with an empty game configuration generated PhysX High successfully. The game also selected different graphics settings in that run, so the benchmark table uses the existing 1280 × 800 configuration.
