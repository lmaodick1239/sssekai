# Project SEKAI Reverse Engineering Analysis — Part 3
## Rendering Pipeline, Mesh System, Live2D, and Spine Gaps

---

## 1. Rendering Pipeline and Shader System

### 1.1 What is documented

The archive post (Part 7) identifies the game's NPR (Non-Photorealistic Rendering) character shader as a four-texture toon setup:

| Texture suffix | Role |
|---|---|
| `tex_[...]_C` | Color map (base albedo) |
| `tex_[...]_S` | Shadow color map (darker palette for unlit areas) |
| `tex_[...]_H` | Highlight map — R: skin tone ID, G: specular mask, B: NPR shadow threshold, A: glossiness (post 3rd-anniversary JP) |
| `tex_[...]_LUT` / `tex_[...]_ctrl` | Stage lighting look-up table (camera-facing) |

The shading model is threshold-based toon diffuse: NdotL is compared against a threshold derived from the `_H` B-channel, selecting either the color map or shadow map sample. The `sssekai_blender_io` Blender addon ships a `.blend` file (`assets/SekaiShaderStandalone.blend`) with Geometry Nodes for outline and a node group approximating this model.

Vertex color channels encode per-vertex data:
- R channel: outline mask (1 = receive outline, 0 = no outline)
- G channel: specular intensity weight

### 1.2 Gap: full shader parameter mapping

The archive post's shader analysis was done via visual inspection and is acknowledged incomplete. Specific unknowns:

**Gap 1:** The `_H` A-channel (glossiness) was only identified post 3rd-anniversary. Older archived models may have incorrect glossiness handling in the Blender importer.

**Gap 2:** Stage prop and background object shaders are not analyzed. Character body/face shaders are covered but environment assets (stage floors, lighting rigs, crowd geometry) use different shaders. The `shader/live` dependency listed in the AB catalogue entry for every live PV asset confirms a separate live-specific shader bundle exists but its internals are undocumented.

**Gap 3:** The stage lighting LUT texture (`tex_[...]_LUT`) usage is partially described — it is a camera-facing color ramp for ambient/directional light color correction — but the UV projection and blend mode are not precisely specified. The Blender approximation uses a simplified directional mix rather than the exact spherical UV projection the game uses.

**Gap 4:** The `B` channel of vertex color is listed as unused in the archive post. Its actual role (if any) in newer shader versions is unknown.

**Development direction:** Attach a GPU frame capture tool (RenderDoc on Android via Vulkan, or GLES debug layer) to a running PV. Inspect the shader uniforms per draw call for the character material. An LLM can assist in interpreting a RenderDoc capture by reading the SPIR-V or GLSL disassembly and mapping uniform names to the texture slots seen in the AB.

### 1.3 Gap: face/eye shader and UV animation

Project SEKAI characters have animated eye highlights and dynamic face expressions that go beyond the Live2D model in 3D live mode. The face mesh is a separate AB (`face/` path prefix), and the archive post notes that the face root bone must be manually attached to the body neck bone.

**Gap:** The face expression blend shapes use CRC32-hashed names (resolved via the `inv_crc32.py` script in `sssekai_blender_io/scripts/`). However, how the game drives the blendshape weights at runtime — whether via AnimationClip float curves, a separate MonoBehaviour controller, or the RLA `shapeDatas` array — is not fully documented.

Looking at [`decode_streaming_data()`](../../sssekai/fmt/rla.py:118), the `get_next_pose_data` lambda includes:

```python
"shapeDatas": get_next_array(get_next_float),  # [0,100]
```

This is the real-time blendshape weight stream, range 0–100. But the mapping from `shapeDatas` index to blendshape name is undocumented — it is assumed to follow the order of blend shapes in the MOC3 parameter list, but this is not verified.

**Development direction:** Capture an RLA session while triggering known expressions (smile, cry, surprise) and correlate `shapeDatas` index positions with observed visual changes to build a ground-truth index→name map. Then cross-reference against the blendshape name list extracted from the face mesh AB.

---

## 2. Mesh System Gaps

### 2.1 Body/face mesh split

The game stores character geometry as two separate ABs: body (full body skinned mesh) and face (head skinned mesh with blendshapes). The Blender importer handles this, but the `BoneAttach` Unity script workaround shown in the archive post (attaching face Neck bone to body Neck bone at runtime) is a manual step in Blender.

**Gap:** The Blender importer does not auto-detect and auto-parent the face root bone. The user must do this manually per character import.

**Development direction:** In the importer, after loading both body and face ABs, search for a bone named `Neck` (or the localized equivalent) in each armature and automatically create a Child-Of constraint or merge the armatures with a bone parent.

### 2.2 LOD meshes

The AB catalogue contains multiple LOD variants for some meshes (identifiable by `_lod1`, `_lod2` suffixes or by separate AB paths). The importer always loads the highest LOD available.

**Gap:** No LOD-aware selection or import of all LOD levels as Blender LOD objects.

### 2.3 Physics simulation: `sekai_rigidbody`

The `sssekai_blender_io` addon includes a `sekai_rigidbody` operator (`blender/operators/sekai_rigidbody.py`) and a corresponding test (`tests/test_rigidbody.py`). This handles cloth/hair physics chains.

**Gap:** The physics simulation in-game uses Unity's built-in `Cloth` component and custom `SpringBone`-style chains. The exact spring parameters (stiffness, damping, gravity scale, collision radii) are stored in `MonoBehaviour` data on the bone chain objects. The Blender addon maps these to rigid body constraints but the fidelity of the mapping to Unity's actual simulation is not validated — hair and skirt motion in Blender renders will not match the game exactly.

**Development direction:** Extract the `SpringBone` component parameters via `read_typetree()` for a known character, compare simulated motion in Unity (via AssetRipper reimport) against the Blender rigid body simulation, and tune the constraint parameters.

---

## 3. Live2D Gaps

### 3.1 MOC3 partial read

[`sssekai/fmt/moc3.py`](../../sssekai/fmt/moc3.py) reads only Part names and Parameter names from the `.moc3` binary for the purpose of building the CRC32 lookup table. The comment `# TODO: Other fields` at line 22 is explicit.

Full MOC3 fields that are not read include:
- **Warp Deformer** and **Rotation Deformer** definitions
- **Drawable** mesh geometry (vertex positions, UV coords, draw order)
- **Physics** parameter links
- **Glue** deformer definitions (added in MOC3 v4.x)
- **Parameter group** and **blend shape** definitions (MOC3 v4.2+)

**Gap 1:** The CRC table builder only needs Part/Parameter names, so in the current toolchain this is sufficient. But there is no standalone MOC3 parser/viewer in the ecosystem — users must load the file in the official Live2D Cubism Editor to inspect the model structure.

**Gap 2:** MOC3 blend shape parameters (separate from Unity mesh blendshapes) are not extracted. These control cross-parameter interpolation within the Live2D model and are invisible to the `motion3.json` converter.

**Development direction:** Implement a complete MOC3 reader based on the `moc3.hexpat` ImHex pattern (already referenced in the source). Output a structured JSON representation of the full model graph. This would enable:
- Offline validation of motion3 curves against the parameter range/default defined in MOC3
- Extraction of drawable mesh geometry for custom rendering without the Cubism SDK

### 3.2 Live2D physics simulation

The `.physics3.json` file controls spring-physics simulation for hair/ribbon/bow elements. It is extracted verbatim. The game runs the CubismPhysics engine from the Live2D SDK, which is not replicated in the Blender toolchain.

**Gap:** No Blender physics rig is generated from `.physics3.json`. Hair and dangling elements in Live2D characters are static in the Blender output.

### 3.3 Live2D expression files

Live2D models can have `.exp3.json` expression files (face expression presets). These are not extracted by `live2dextract.py`.

**Gap:** Expression presets are dropped during extraction. The extractor only handles `.moc3`, `.model3`, `.physics3`, textures, and `AnimationClip` motions.

---

## 4. Spine Gaps

### 4.1 What is covered

[`sssekai/entrypoint/spineextract.py`](../../sssekai/entrypoint/spineextract.py) extracts `.atlas.txt`, `.skel.bytes`, and associated PNG textures for Spine v3/v4 skeletons used in 2D UI elements, card illustrations, and story mode cutscenes.

### 4.2 Gap: binary skeleton version detection

The `.skel.bytes` file is the Spine binary skeleton format. The Spine runtime is not backwards-compatible across major versions — v3.x and v4.x skeletons have different binary layouts. The extractor writes the raw binary without recording the Spine SDK version used.

**Gap:** Users who open the `.skel.bytes` in Spine Editor or a runtime must guess the version. The game has migrated Spine SDK versions across major updates; assets from different eras require different reader versions.

**Development direction:** The first 4 bytes of a `.skel` binary encode a version string. Parse it during extraction and either embed the version in the output filename or write a sidecar `.meta.json` file.

### 4.3 Gap: no Spine animation export to other formats

`.skel.bytes` is a proprietary binary format. There is no converter in the toolchain that outputs Spine animations as glTF, BVH, or any other interchange format usable outside of the official Spine Editor (which requires a license).

**Development direction:** Implement a binary skeleton reader that extracts bone hierarchy, attachment names, and animation track data from the known Spine binary format spec (the spec is publicly documented by Esoteric Software). Output as a simple JSON that an LLM could assist in mapping to glTF morph targets or Blender shape key actions.

---

## 5. Stage and Environment Assets

### 5.1 Stage set geometry

Stage geometry for live PVs is stored under `live_pv/stage/` in the AB catalogue. These are standard Unity mesh assets (no custom obfuscation beyond the standard AB header decryption). They are not handled by any dedicated toolpath in sssekai.

**Gap:** No stage import pipeline exists. The Blender importer focuses on characters. A full scene reconstruction (character + stage + lighting) is not possible with the current toolchain alone.

### 5.2 Timeline / playable director data

The `playTimelineId` field in RLA `StatusData` packets references Unity Playable Director timeline assets. These control camera animation, lighting transitions, and object choreography during a live performance. The timeline asset format is a Unity `TimelineAsset` (a serialized `MonoBehaviour`).

**Gap:** Timeline assets are not extracted or parsed. Camera animation data (which would be critical for scene reconstruction and MV recreation) lives in the timeline, not in standalone `AnimationClip` assets.

**Development direction:** Use `read_typetree()` on `TimelineAsset` MonoBehaviours to dump the track/clip structure. Camera animation tracks typically embed `AnimationClip` references that can then be processed through the existing `AnimationHelper` pipeline.

---

*Continue in [part4-llm-assisted-re-workflows.md](./part4-llm-assisted-re-workflows.md)*
