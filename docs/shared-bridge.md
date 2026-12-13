# Shared bridge profiles

Deck Physics 0.5.0 bundles a matched set of Wine modules, ZLUDA and Asylum helpers. Use **Download patches** for each game, select the full profile and its dependencies, then choose **Set Up Game**. No branch selection or environment editing is needed in Steam.

## Source branches

| Repository | Branch | Responsibility |
| --- | --- | --- |
| [zluda-wine](https://github.com/mbushuev/zluda-wine/tree/deck-physics) | `deck-physics` | Shared Windows and Unix bridge, checked worker hooks, Asylum RRB helper and City particle preparation |
| [ZLUDA](https://github.com/mbushuev/ZLUDA/tree/deck-physics) | `deck-physics` | Linux texture retirement, ownership query and profile-specific registered texture capacity |
| zluda-wine | `batman-asylum` | Reference for the earlier Asylum-only bridge |
| ZLUDA | `arkham-city-texture-cleanup` | Earlier worker experiment, missing the RRB ownership check |
| Deck Physics | `main` | Installer, bundle validation, profile selection and tests |
| Deck Physics patches | `main` | Asylum and City patch sources and downloadable packages |

The two `deck-physics` branches are independent Git histories. Build both.
The existing Alice, Mafia II and Borderlands 2 paths stay in place.

## Activation

Patch authors set the following values in the `environment` object of
`patch.json`. These examples show the shared switches only. Keep the
existing dependencies, generated inputs and per-game patch settings.

| Setting | Asylum, Steam 35140 | City, Steam 200260 |
| --- | --- | --- |
| Patch ID | `batman-physics-performance` | `arkham-city-physics-performance` |
| `DECK_PHYSICS_PROFILE` | `arkham-asylum` | `arkham-city` |
| `DECK_PHYSICS_BATMAN_WORKERS` | `4` | `4` |
| `ZLUDA_RRB_TEXTURE_CACHE` | `64` | Unset, keeps eight states |
| `ZLUDA_ASYNC_TEXTURE_CLEANUP` | `0` by default, `1` for comparison | `1` by default |
| `ZLUDA_WINE_RRB_PHASES` | `1` | Unset |
| `AMD_CU_MASK` | `0x3f` via the GPU mask patch | Cleared by the City launcher |
| `CITY_EMITTER_POSE` | Unset | `parallel` |
| `CITY_FUSED` | Unset | `on` |
| `CITY_POST_COLOR` | Unset | `on` |

If an older download has the same patch ID, select the patch row and choose
**Use downloaded copy** after refreshing the catalog. Check the profile name
in the details. This changes only the selected patch.
Install the full patch for the selected game with **Set Up Game**. Start a
new game process for every flag change. The launcher rebuilds the reserved
switches from the matching game and full patch after reading the manifest.
Leave global Steam and shell environments unchanged. Both profiles can
be installed together. Each running process has one selector, cache and
worker. Two different game windows running concurrently have separate
state, but they share the GPU. Concurrent gameplay was not benchmarked.

### Asylum

The launcher supplies the local module index through
`ZLUDA_WINE_LEGACY_PTX_INDEX`. The phased RRB solver uses those modules.
The Asylum settings `DECK_PHYSICS_RRB_CPU`, `DECK_PHYSICS_RRB_NATIVE`,
`DECK_PHYSICS_RRB_FAST_ERROR` and `DECK_PHYSICS_BATMAN_SHARED_RUBBLE`
stay with the full package. The launcher sets `RRB_LINEAR_VIEWS=1`
and provides the native view cache and CPU mappings.

The shared driver reads the capacity once. The launcher calculates
`DECK_PHYSICS_RRB_BACKEND_SHA256` from the checked bundle. The paper
patch verifies the loaded image and skips legacy offset edits for this
driver. Never put that digest in a patch manifest. Only the exact original
driver uses the old offsets.

The worker starts only after a successful device wait. It can retire up to
32 unused handles per batch. The helper answers
`deck_physics_rrb_owns_texture_v1` for each handle. Owned views stay on
the calling thread so its queue and completion token remain valid. An
older helper with no ownership query keeps all retirement synchronous.
The next registry operation drains pending work. Active bindings, GPU
waits and pressure limits are preserved.

### City

The launcher supplies the verified original PhysXCore as
`ZLUDA_WINE_CITY_UNUSED_REFERENCE`. Only exact audited module matches
can defer unused bindings. The parallel emitter path prepares particle
transforms. Fused processing publishes rows in their original order.
Post-color processing packs vertex colors. The profile uses the full
GPU and its own wait policy. The legacy `CITY_PROMPT_MODE=lazy` setting
is inert without the optional diagnostic action hook.

## Staging a build

The release builder pins both archives in `packaging/upstream.json`. It ignores local backends, checks the digests and stages the verified files automatically. To test a pair separately from the release build, use these steps.

1. Build the matching Wine branch with its pinned SDK and verify the
   extracted package against `MODULES.sha256`. Keep `bridge` and
   `native` together under `build/wine-package`.
2. Build the full ZLUDA branch with the pinned compiler dependencies.
   Place its Linux driver in `build/driver/libcuda.so.1`.
3. From the installer repository, stage the trusted local build in a
   fresh directory before assembling the installer.

```sh
python3 packaging/Stage-SharedBridge.py \
  --driver build/driver/libcuda.so.1 \
  --package build/wine-package \
  --output runtime/backends/deck-physics
python3 -B -m unittest discover -s tests
```

The staging tool writes `sha256.json` for the six files. The hashes check
consistency after staging. Verify provenance separately before staging.
The installer also lists runtime files in its package digest manifest.
Missing files, symlinks or digest mismatches fall back to the original
per-game path. The earlier opt-in City-only driver can still be selected
when present. Remove the selector and rebuild the patch to restore the
per-game path. To disable only the worker set the cleanup switch to `0`.

## Building and checking the Linux driver

The installer uses Wine bridge commit
`23ef898a65530902ae9b13ed11b01b8e3e8eb187` and ZLUDA commit
`40c628d1f09cadaa4284e13600af56342dc903c6`. See the build workflows in each pinned revision.
Match the HIP libraries to the installer. In a clean checkout of the
ZLUDA branch, use the submodule revisions recorded by Git. The compiler
comes from LLVM `c83b929` (24.0.0), including its libc sources. HiGHS
is pinned at `364c83a`. The host compiler in the test SDK is Clang 19.

```sh
git submodule update --init --recursive
git lfs pull
git submodule status
git rev-parse HEAD
cargo build --locked --release -p zluda
```

Build inside the Steam Linux Runtime 4 SDK using Rust, Clang, CMake,
Ninja and a linkable `libamdhip64.so` from the matched runtime. In
the test environment the link name points at `libamdhip64.so.7` in
a separate build directory on `LIBRARY_PATH`. Keep the toolchain and
source trees outside the installer. The build output is
`target/release/libnvcuda.so`. Use the full ZLUDA commit ID for the
cache version. When building an exported source tree, verify the input
revision first and set `VERGEN_GIT_SHA` to that ID.

On the Deck, run this check from the installer checkout after staging.
Supply the directory containing the packaged HIP libraries.

```sh
python3 -B packaging/Check-SharedJit.py \
  --driver runtime/backends/deck-physics/libcuda.so.1 \
  --hip build/valve11-addon/lib \
  --revision 40c628d1f09cadaa4284e13600af56342dc903c6
```

The check runs a small PTX kernel in two separate processes using a
temporary ZLUDA cache. Both outputs must match the CPU reference.
The second process must access the same row with the same binary digest
and a later access time. A different revision or a missing compiler
fails the check. This exercises the Linux driver independently of the
Wine bridge and the two games.

## Validation before distribution

Check cold compilation from an empty private GPU cache on Deck. Run the
Scarecrow checkpoint and the City debris corridor with PhysX High and four
workers. Confirm the mapped driver digest, debris motion, texture hits,
normal exit and save integrity. Compare the same camera and gameplay
windows. Keep menu frames out of the results. Recheck the other game
profiles with the shared bundle present. The local warm-cache driver is
deliberately rejected by staging and installer packaging.
