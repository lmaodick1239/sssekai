# Project SEKAI Reverse Engineering Analysis — Part 2
## Animation System, RLA Streaming Protocol, and Audio/Video Gaps

---

## 1. Unity AnimationClip System

### 1.1 What is covered

[`sssekai/unity/AnimationClip.py`](../../sssekai/unity/AnimationClip.py) implements a complete reader for post-build Unity `AnimationClip` data. It handles all three internal clip storage formats:

- **StreamedClip** — keyframe-reduced curves stored with Hermite tangents, read by [`read_streamed_clip_frames()`](../../sssekai/unity/AnimationClip.py:150)
- **DenseClip** — fixed-sample-rate linear arrays, read directly from `m_DenseClip.m_SampleArray`
- **ConstantClip** — unchanging values, read as two identical keyframes at start and stop time

The [`AnimationHelper.process()`](../../sssekai/unity/AnimationClip.py:525) method unifies all three into a single curve dictionary keyed by `(path_crc32, attribute)`. Hermite interpolation is implemented via [`KeyframeHelper.interpolate_cubic_hermite_unit()`](../../sssekai/unity/AnimationClip.py:199).

### 1.2 Known gaps: PPtr curves

In two places, PPtr curve support is explicitly deferred:

```python
# sssekai/unity/AnimationClip.py:324
elif binding.isPPtrCurve:
    # !! TODO PPtr curves not yet implemented
    pass
```

```python
# sssekai/unity/AnimationClip.py:517
# ! TODO: PPtr curves not yet supported
# process_curves(src.m_PPtrCurves, ClassIDType.PPtr)
```

**What PPtr curves are:** These are Unity's mechanism for animating object references — swapping a `Material`, `Sprite`, or `Mesh` reference on a frame boundary. In Project SEKAI this most likely governs:
- Costume/material swaps during live performances (character outfit changes mid-song)
- Sprite-based expression/emotion sheet swaps on face rigs
- Prop attachment/detachment sequences in MV choreography

**Gap:** Any animation that relies on PPtr curves for material or sprite swapping will import incorrectly — the swap events will be silently dropped. The Blender importer will produce meshes that never change materials, which is visually incorrect for anything using timed costume or expression changes.

**Development direction:** Implement [`_read_clip_keyframe()`](../../sssekai/unity/AnimationClip.py:299) for the `isPPtrCurve` branch. A PPtr curve keyframe consists of a `(fileID, pathID)` pair; the importer needs to resolve these to actual Unity objects (materials, textures) and in Blender expose them as material slot index keyframes or NLA strip markers.

### 1.3 Muscle clip / Humanoid animation

[`AnimationHelper.process()`](../../sssekai/unity/AnimationClip.py:525) reads `m_MuscleClip.m_Clip.data` — this is the Unity Humanoid muscle clip. However, the curves are stored as generic bindings keyed by CRC32 path hashes, not as named human muscle indices.

**Gap:** When a clip uses the Humanoid rig retargeting system (muscle curves for `LeftArm.x`, `RightLeg.y`, etc.), the path hash has no corresponding string in the `InvCRC` map. The current code will import the values correctly but label them with their raw CRC32 hash rather than the muscle name. In Blender this means armature constraints driven by muscle channels will not auto-bind.

**Development direction:** The muscle index → name table is fixed in Unity's Humanoid specification and available from the Unity C# source. Build a static lookup `{muscle_index → muscle_name_string}` and use it to populate `InvCRC` for humanoid clips. This is a one-time table construction, not ongoing RE work.

### 1.4 Legacy vs. post-build clip divergence

[`AnimationHelper.process_legacy()`](../../sssekai/unity/AnimationClip.py:469) handles pre-build clips (`.anim` source files baked into the bundle without the Optimizer pass). The archive post notes that these retain their original path strings rather than CRC32 hashes.

**Gap:** There is no automated detection of whether a given bundle uses legacy or post-build clips. The code in [`from_clip()`](../../sssekai/unity/AnimationClip.py:650) checks `src.m_Legacy`, but certain Unity versions emit `m_Legacy = False` on clips that were authored as Legacy but compiled with a specific Unity 2020.x LTS flag.

---

## 2. RLA Streaming Live Protocol

### 2.1 What is covered

[`sssekai/fmt/rla.py`](../../sssekai/fmt/rla.py) implements the full on-wire protocol for the game's real-time live streaming system. The `RTVL` frame envelope (`decode_buffer_base64()`), gzip/raw payload decompression (`decode_buffer_payload()`), and the bitmask-compressed serialization scheme (`decode_streaming_data()`) for all seven known decoder signatures are implemented:

| Sig | Type | Coverage |
|---|---|---|
| 0 | `MotionData` | Full |
| 1 | `MotionCaptureData` | Full |
| 2 | `SoundData` (raw PCM + HCA) | Full parse; HCA decode requires PyCriCodecsEx |
| 3 | `StatusData` (stage + character) | Full, versioned v1.0–v1.7 |
| 4 | `VirtualLiveMessageData` | Full (msgpack inner payload) |
| 5 | `ComplementInfoData` | Full |

Version tracking covers `(1,0)` through `(1,7)` with conditional field inclusion per version boundary.

### 2.2 Gap: `unk0`, `unk1` in StatusData

Inside [`read_stage_status`](../../sssekai/fmt/rla.py:321) there are two explicitly unknown bytes:

```python
"unk0": get_next_byte(),
"unk1": get_next_byte(),
```

These appear in every `StatusData` packet before `playTimelineId`. They are preserved in the output JSON but their semantics are unknown. Candidate interpretations:
- A sync/heartbeat counter
- A server-assigned slot index for the virtual live room
- A compression hint for the next packet

**Development direction:** Correlate `unk0`/`unk1` values against `liveState`, `musicSetlistIndex`, and timestamps across a large corpus of archived RLA files. An LLM can assist here: feed it 20–30 consecutive `StatusData` frames as JSON and ask it to identify any apparent periodicity or state correlation for `unk0`/`unk1`.

### 2.3 Gap: VirtualLiveMessageData inner schema

The msgpack payload inside `VirtualLiveMessageData` (decoder sig 4) is parsed and returned raw. The archive post references two IL2CPP class names:

- `CP_BinarySerializer__Deserialize_OtherRoomMessageData`
- `CP_BinarySerializer__Deserialize_OtherRoomActionData`

These correspond to in-game chat messages and audience action packets (cheering, card raising, etc.), but the msgpack field schema for each `messageId` is undocumented.

**Gap:** The `messageId` discriminator is parsed but not dispatched to typed sub-parsers. Every message is returned as a raw msgpack dict regardless of message type.

**Development direction:** Use the IL2CPP dump to locate `OtherRoomMessageData` and `OtherRoomActionData` class fields. Generate typed dataclasses. An LLM is very effective here: give it the class dump and ask it to produce a Python `@dataclass` with field names and types, then map `messageId` values to their corresponding class.

### 2.4 Gap: `ComplementInfoData` semantics

Decoder signature 5 returns `infoType` (int) and `infoData` (string), both untyped. The `infoType` discriminator values are entirely undocumented. In production VirtualLive streams this packet likely carries:
- Setlist advance notifications
- Server-side sync resets
- Audience count updates

**Gap:** Zero documentation of `infoType` enum values.

### 2.5 Gap: live RLA capture tooling

The `rla2json` entrypoint handles both archived `.rla` files from the AB cache and raw packet directories. However, there is no turnkey packet-capture pipeline that hooks the SSE (Server-Sent Events) HTTP stream during an active VirtualLive event and writes packets to disk in real time.

**Development direction:** Write a mitmproxy addon script that intercepts the SSE endpoint (identifiable by the `RTVL` magic in the response body), timestamps each `data:` line, and writes them to a directory compatible with `rla2json`'s directory-mode reader.

---

## 3. Audio/Video Gaps

### 3.1 USM demux: thin wrapper, no audio decode

[`sssekai/entrypoint/usmdemux.py`](../../sssekai/entrypoint/usmdemux.py) concatenates the chunked USM TextAsset blobs from the AB into a single `.usm` file. It relies on the optional `PyCriCodecsEx` extra for actual HCA decode, but this is not wired up in the CLI — `usmdemux` only produces the raw `.usm` file.

**Gap 1:** No automated pipeline from `.usm` → demuxed video (VP9/H.264) + audio (HCA → WAV). The user must run WannaCRI or VGAudioCLI separately.

**Gap 2:** HCA audio in `SoundData` RLA packets (streaming live audio) is stripped of its metadata header (`start = raw_data.find(b"\xff\xff")` in `rla2json.py`). The resulting `.hca` files may not be directly decodable without reconstructing the CRI HCA header (codec parameters, loop points, channel count).

**Development direction:**
- Add a `sssekai usmdemux --decode` flag that shells out to `PyCriCodecsEx` if available and produces `.wav` output alongside the raw stream files.
- Document the HCA header reconstruction procedure for streaming HCA fragments: the channel count and sample rate are already available in the RLA `SoundData` frame; the remaining header fields (version, block size, ATH type) can be inferred from the game version or hardcoded from known CRI middleware defaults.

### 3.2 Background music (BGM) format

The AB cache contains voice-over (`voice/`) and background music (`bgm/`) assets stored as CriWare `.acb`/`.awb` archives (not USM). These are distinct from the USM movie containers.

**Gap:** sssekai has no `.acb`/`.awb` extraction path. The `criware` extra installs `PyCriCodecsEx` but there is no entrypoint that walks the BGM AB catalogue, extracts `.acb` containers, and decodes their embedded HCA tracks.

**Development direction:** Add a `sssekai bgmextract` subcommand that uses `PyCriCodecsEx` (or calls `VGAudioCLI` via subprocess) to batch-extract all BGM tracks from the AB cache to named `.wav` files, using the asset path as the output filename.

### 3.3 Sound effects and voice packs

Similar gap to BGM. The `voice/` category contains per-character, per-event voice lines. The `se/` category contains sound effects. Both are `.acb`/`.awb` container format.

**Gap:** No inventory or batch extraction tooling exists for these categories.

---

*Continue in [part3-rendering-mesh-live2d-spine-gaps.md](./part3-rendering-mesh-live2d-spine-gaps.md)*
