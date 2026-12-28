# Terminus adaptation for iPhone12,3 on 27.0 Beta 4 (24A5390f)

Status: **offline-validated research build, not hardware-validated.**
This is a genuine adaptation of the kernelcache parser and A13 carrier
selection. It does not add a device/build whitelist and does not claim that
kernel read/write is working on the target device.

## Target

- Device: iPhone 11 Pro (`iPhone12,3`, board `d421ap`)
- iOS: 27.0 Beta 4, build `24A5390f`
- Exact kernelcache: `kernelcache.release.iphone12` from the
  `iPhone12,3,iPhone12,5_27.0_24A5390f_Restore.ipsw` restore image
  (`https://updates.cdn-apple.com/2026SpringSeed/fullrestores/140-57661/BD30263B-F01D-4009-A05A-2DB9AD23AC0F/iPhone12,3,iPhone12,5_27.0_24A5390f_Restore.ipsw`)
- IM4P: 22,017,017 bytes,
  SHA-256 `8a4a15b0eb8ffe678b0921f8fb7494b7a42261af6e18e66348dffa7db3f0801b`
- Decoded fileset: 68,141,056 bytes,
  SHA-256 `b987bdbdcfe7a665080c6b05fbd7d984207c5a38bcf2f6c2338859cb0c233fe1`
- Targets running 27.3 or later are not usable: upstream reports that 27.3 Beta
  1 (`24C5037i`) fixed the ANE parser bug and the LZFSE disclosure. Do not
  update the device if this work is to be tested.

## Changes

1. **Accepted PACIBSP-only function entries in the kernelcache parser.**
   `KRWFindFunctionStart` previously stopped only at `BTI C` (`0xd503245f`).
   The 24A5390f ANE driver has functions whose first instruction is `PACIBSP`
   (`0xd503237f`), which made the planar-helper caller resolution ambiguous.
   The parser now also recognises `PACIBSP`; if it immediately follows `BTI C`,
   the returned start is still the `BTI C`. Baseline builds are unchanged.

2. **Added the A13 redirect carrier plan in `KRWTargetConfigure`.**
   The exact 24A5390f kernelcache derives redirect geometry
   (`readPostObjectLinkOffset=0x2700`, read sink planes 237/238, write sink
   planes 93/94). For `hwxCPUSubtype == 3` and redirect geometry, the plan now
   selects:
   - generic read model (`read_template`) instead of the native H12 read model;
   - H12 one-map zero model (`zero_h12_template`, `zeroMapCount=1`);
   - transient zero write (`transientZeroWrite=YES`);
   - max-write completion acceptance (`writeMaxCompletes=YES`);
   - exact-write caller procedure at plane 163 instead of 165.
   The existing A13 legacy plan is unchanged.

3. **Accepted the completed max-write load shape for that plan.**
   `write64_max` now accepts a live program with the confirmed shape
   (7 inputs, 1 output, no exception) when `writeMaxCompletes` is set, matching
   the A13 redirect behavior. The previous redirect and S6 acceptance rules are
   preserved.

4. **Added a redirect case for subtype 3 to the runtime layout tests.**
   `tests/runtime_layout_tests.m` now exercises `39/3/redirect` and asserts the
   generic read carrier, write-max completion flag, and exact caller plane 163.

## Evidence

### Offline parser and layout

- Original parser on the original 24A5390f kernelcache:
  `resolve failed: ANE planar helper caller is missing or ambiguous`.
- Patched parser on the original 24A5390f kernelcache resolves:
  - `staticKernelBase=0xfffffff00700c000`, `aneGeneration=11`
  - `imageSize=0x403c000`, `scratchBase=0xfffffff00b019d98`
  - host: `0xfffffff00ad10130 / 0xfffffff00ad9f920`
  - bulk: `0xfffffff00ad10220 / 0xfffffff00ad9fbbc`
  - socket: `0xfffffff00add9158 / 0xfffffff007c6df58 / 0xfffffff007c6df60 / 0xfffffff00ad980f8`
  - remote: `0xfffffff00a236268`, spill `-72`, mutex `0x430`, ctid `0x4d8`,
    ipc `0x423`, ast `0x424`, guard `0x5ec`, action `0x20`
  - geometry: `link=0x2700`, read `237/238`, write `93/94`
- The same layout values were produced by the unmodified upstream parser when
  run on an offline copy of the 24A5390f kernelcache whose three relevant
  function-entry bytes were changed from `PACIBSP` to `BTI C`. This confirms
  that the parser change is the only difference needed for layout derivation;
  those bytes are not modified in the real kernelcache used by the app.
- Baseline regressions pass with the patched parser:
  - iPhone12,3 / 24B156 derives legacy geometry (`link=0`, read `235/236`,
    write `91/92`) exactly as before.
  - iPhone12,8 / 24A446 derives redirect geometry (`link=0x2710`, read
    `237/238`, write `93/94`) exactly as before.

### Why the A13 redirect plan is the expected carrier set

The upstream project documents iPhone12,8 on 27.0.1 / 24A446 as
hardware-validated (`readme.md`). The older Dopamine fork's static profile for
`iphone12,8-24A446` in
`geeeeethub/Dopamine@e7c0d1a` records the same redirect geometry and uses:

- `KRWCapabilityTransientZeroWrite`
- `KRWCapabilityWriteMaxCompletes`
- `readTemplate = "read_template"` (generic)
- `zeroTemplate = "zero_h12_template"`, `zeroMapCount = 1`
- `exactCallerProcedureLowPlane = 163`

The 24A5390f layout is also an A13/H11 redirect geometry, so the adaptation
uses that validated A13 redirect carrier set. The exact plane 163 value and
completion behavior for 24A5390f specifically remain inferences until tested
on hardware.

## Build and test

The repository includes `.github/workflows/build-24a5390f.yml`, which runs
`tests/audit_static.py` (including the new target-plan test), builds Terminus,
downloads and verifies the exact kernelcache with
`tools/fetch_exact_kernelcache.py`, embeds it as
`Payload/Terminus.app/kernelcache.iPhone12,3-24A5390f`, and uploads an unsigned
IPA artifact. No release is published.

An initial intermediate build succeeded on a GitHub-hosted `xcode-27` runner
with Xcode 27.2, but subsequent runs failed to allocate `xcode-27` and
`macos-26` runners after 15 minutes (an infrastructure error, before any step
ran). The workflow therefore uses the standard `macos-15` runner with Xcode
26.3 and overrides `IPHONEOS_DEPLOYMENT_TARGET=26.0`. The source uses no iOS
27-only APIs; the minimum deployment target only affects which OS versions can
install the app, not its runtime behavior on iOS 27.0.

Local equivalent (Xcode 26.3 or newer; adjust the path if using Xcode 27.2):

```sh
export DEVELOPER_DIR=/Applications/Xcode_26.3.app/Contents/Developer
python3 tests/audit_static.py
xcodebuild -project Terminus.xcodeproj -scheme Terminus \
  -configuration Release -sdk iphoneos \
  -destination 'generic/platform=iOS' \
  -derivedDataPath "$RUNNER_TEMP/Terminus" \
  CODE_SIGNING_ALLOWED=NO IPHONEOS_DEPLOYMENT_TARGET=26.0 clean build
python3 tools/fetch_exact_kernelcache.py
cp kernelcache-24A5390f/kernelcache.iPhone12,3-24A5390f.im4p \
  "$RUNNER_TEMP/Terminus/Build/Products/Release-iphoneos/Terminus.app/kernelcache.iPhone12,3-24A5390f"
```

## Hardware test and risks

This is a kernel exploit development build for a single beta build. A wrong
carrier or layout can cause a kernel panic, boot loop, or data loss. The user
has accepted brick risk. Back up the device and do not update to 27.3+ before
testing.

On launch, the app automatically starts initialization and prints its log.
Expected successful milestones include `KASLR using bundled exact-build
kernelcache`, derived kernel layout, `KRW ANE transport ready`, and a final
`READY` stage with a kernel base and slide. A failure will show a `FAIL` stage
and message; a panic/restart may leave no app log. Capture the complete screen
after the first run before retrying. Reboot before repeated attempts if a run
does not complete cleanly.
