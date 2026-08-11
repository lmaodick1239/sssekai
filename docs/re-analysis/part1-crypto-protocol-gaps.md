# Project SEKAI Reverse Engineering Analysis — Part 1
## Documented Surface, Crypto Gaps, and AB/API Protocol

---

## 1. What Is Already Documented

The mos9527 archive post (cutoff 2024-01-05, revised 2024-09-26) and the sssekai codebase together cover:

| Area | Status | Entry point / file |
|---|---|---|
| IL2CPP metadata XOR de-obfuscation | Done | [`sssekai/entrypoint/il2cpp.py`](../../sssekai/entrypoint/il2cpp.py) |
| AssetBundle header bit-inversion decryption | Done | [`sssekai/crypto/AssetBundle.py`](../../sssekai/crypto/AssetBundle.py) |
| API AES-128-CBC en/decryption | Done | [`sssekai/crypto/APIManager.py`](../../sssekai/crypto/APIManager.py) |
| AssetBundle catalogue download + local SQLite cache | Done | [`sssekai/abcache/__init__.py`](../../sssekai/abcache/__init__.py) |
| Anonymous SEGA account registration | Done | [`sssekai/abcache/auth.py`](../../sssekai/abcache/auth.py) |
| USM/HCA CriWare demux | Done (thin wrapper) | [`sssekai/entrypoint/usmdemux.py`](../../sssekai/entrypoint/usmdemux.py) |
| Spine `.skel`/`.atlas` extraction | Done | [`sssekai/entrypoint/spineextract.py`](../../sssekai/entrypoint/spineextract.py) |
| Live2D `.moc3`/`.model3`/`.physics3` extraction | Done | [`sssekai/entrypoint/live2dextract.py`](../../sssekai/entrypoint/live2dextract.py) |
| Live2D AnimationClip → `.motion3.json` conversion | Done | [`sssekai/fmt/motion3.py`](../../sssekai/fmt/motion3.py) |
| MOC3 part/parameter name extraction | Partial | [`sssekai/fmt/moc3.py`](../../sssekai/fmt/moc3.py) |
| RLA streaming live frame protocol (v1.0–v1.7) | Done | [`sssekai/fmt/rla.py`](../../sssekai/fmt/rla.py) |
| Unity AnimationClip (streamed/dense/constant) parsing | Done | [`sssekai/unity/AnimationClip.py`](../../sssekai/unity/AnimationClip.py) |
| MV MonoBehaviour metadata dump | Done | [`sssekai/entrypoint/mvdata.py`](../../sssekai/entrypoint/mvdata.py) |
| Blender importer (mesh, armature, animation, shader, RLA) | Done | `sssekai_blender_io/` |

---

## 2. IL2CPP / Metadata Gaps

### 2.1 Platform coverage

[`main_il2cpp()`](../../sssekai/entrypoint/il2cpp.py:10) in `il2cpp.py` locates the XOR key by scanning `.rodata` of the Android ELF for the sentinel string `DW_OP_piece not implemented`. The comment says:

> *Verified to work with JP 3.8.1 & 5.5.0*

**Gap:** iOS builds from 5.5.0 onward now also protect metadata (confirmed in the archive post's 2025-07-27 addendum). The XOR-key location heuristic is Android/NDK-specific. No iOS (Mach-O) variant of the key-extraction path exists in sssekai.

**Development direction:** Write a Mach-O analogue using `lief.MachO`. The sentinel may differ; alternatively, use a Frida script to dump the decrypted metadata at runtime (the dynamic path already works on Android and would port directly to iOS jailbroken devices).

### 2.2 BeeByte obfuscation coverage

The archive post notes that some builds use [BeeByte](https://www.beebyte.co.uk/) renaming obfuscation (method/field names shuffled, class names mostly intact). sssekai's IL2CPP tooling stops at decrypting `global-metadata.dat` and copying `il2cpp.so`; it does not attempt to recover semantic names from BeeByte-shuffled symbols.

**Gap:** No automated cross-version symbol diffing or name-recovery heuristic exists in the toolchain.

**Development direction:** After dumping with Il2CppDumper, use an LLM to match shuffled method signatures against a clean reference dump by comparing parameter types, return types, and string literals referenced in the method body. This is tractable because BeeByte only renames, never restructures call graphs.

---

## 3. AssetBundle Crypto Gaps

### 3.1 The decryption is fully understood but version-locked

[`decrypt_iter()`](../../sssekai/crypto/AssetBundle.py:15) implements the single known obfuscation scheme: if the magic bytes are `\x10\x00\x00\x00`, skip 4 bytes, then XOR-invert the first 5 bytes of every 8-byte block in the 128-byte header.

The game has shipped this scheme since at least v2.4.1 and it appears unchanged. However:

**Gap 1:** There is no version-gating or detection logic. If SEGA changes the AB obfuscation in a future update, the tool will silently produce corrupt UnityFS output without a clear error.

**Mitigation direction:** Add a post-decrypt sanity check for the `UnityFS` magic at offset 0 after decryption, and surface a diagnostic if it fails, suggesting the obfuscation scheme may have changed.

**Gap 2:** The `isInverted` flag in the game code implies a second code path where ABs are stored unobfuscated. There is no documentation of which asset categories are delivered unobfuscated in practice.

---

## 4. API Protocol Gaps

### 4.1 Key management across regions

[`SEKAI_APIMANAGER_KEYSETS`](../../sssekai/crypto/APIManager.py:25) in `APIManager.py` hard-codes AES-128-CBC key/IV pairs per region:

```python
"jp": (b"g2fcC0ZczN9MTJ61", b"msx3IV0i9XE5uYZ1"),
"en": (b"\xdf8B\x14...", b"~\x85l\x90..."),  # different key
```

The `en` key is binary-encoded, different from the ASCII keys used by JP/TW/KR/CN. This was extracted via Frida from a specific build.

**Gap 1:** No mechanism exists to detect a key rotation. If SEGA rotates the AES key (they have done so at least once — the archive post shows a different key being used in the earlier EN 2.4.1 build), sssekai will fail silently on API responses.

**Gap 2:** The API schema is treated as opaque MessagePack. There is no typed schema layer mapping response fields to game entities (gacha pulls, music difficulty status, user profile, etc.).

**Development direction:**
- Build a Frida script that hooks `APIManager.get_Crypt()` and logs key/IV changes at startup, writing them to a config file that sssekai reads.
- Use the IL2CPP dump + LLM to generate a typed Python dataclass layer over the MessagePack responses, keyed off the C# class names visible in the dump.

### 4.2 Request authentication / signature headers

The archive post shows HTTP headers like `X-Platform`, `X-DeviceModel`, `X-OperatingSystem` being sent in anonymous registration. The `update_signatures()` call in [`auth.py`](../../sssekai/abcache/auth.py:19) suggests there is a signing/HMAC mechanism on top of the AES payload layer.

**Gap:** The signature header construction logic is in `abcache/__init__.py` but the specifics of what is signed and with what key are not publicly documented in the repository. If the game adds a request-level integrity check (e.g., HMAC-SHA256 over the MessagePack body), existing tooling would break.

---

## 5. Asset Catalogue / CDN Gaps

### 5.1 Platform-specific bundles

The `downloadPath` field in `AssetBundleInfo.json` encodes the target platform in the path prefix (e.g., `android1/`, `android21/`). sssekai's `abcache` resolves these correctly for the configured platform, but there is no tooling to:

- Enumerate the difference set between Android and iOS asset catalogues.
- Download the iOS-specific shader bundles (which contain different shader variants used on Metal).

**Gap:** iOS-specific asset paths (shaders, platform textures) are unreachable unless the user explicitly configures the iOS region endpoint.

### 5.2 Incremental catalogue diffing

The catalogue is a flat JSON object (~13 MB for JP). Each entry has `hash`, `crc`, `md5Hash`, and `fileSize`. sssekai stores this in SQLite but does not track historical catalogue snapshots.

**Gap:** No tooling exists to compute a diff between two catalogue versions to identify new, changed, or removed assets across a game update — useful for tracking content additions.

**Development direction:** Add a `abcache diff --old-db <path> --new-db <path>` subcommand that joins on `bundleName` and reports delta sets, printing human-readable summaries of new song/character/event assets based on bundle path naming conventions.

---

*Continue in [part2-animation-rla-audio-gaps.md](./part2-animation-rla-audio-gaps.md)*
