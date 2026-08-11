# Project SEKAI Reverse Engineering Analysis — Part 4
## LLM-Assisted Reverse Engineering Workflows

---

This section describes concrete workflows where an LLM is a practical collaborative tool
alongside traditional RE instruments (IDA/Ghidra, frida, hex editors, Wireshark/mitmproxy,
UnityPy). Each subsection names the specific gap from Parts 1–3 it addresses, describes what
the human engineer prepares, what they ask the LLM, and what artifact results.

---

## 1. Inferring Struct Layouts from Hex Dumps

**Applicable gap:** Any uncharted binary format — MOC3 fields beyond Part/Parameter names,
Spine binary skeleton headers, RLA `unk0`/`unk1` bytes, HCA streaming audio header reconstruction.

### Workflow

1. **Collect samples.** Dump 4–8 binary files of the same type, varying a single known parameter
   between them (e.g., two MOC3 files from different character models, or three HCA SoundData
   frames from consecutive RLA packets with different channel counts).

2. **Annotate known anchors.** Mark offsets of fields you already know:
   ```
   offset 0x00: magic "MOC3" (4 bytes)
   offset 0x04: version u8
   offset 0x05: isBigEndian u8
   offset 0x40: pCountInfo u32 (pointer to count table)
   ```

3. **Prepare a structured prompt.** Paste the hex dump (xxd or hexdump -C output) alongside
   the anchor annotations. Ask:
   > "Between offset 0x06 and 0x3F is the MOC3 file header. Given the known anchors above,
   > identify candidate fields by aligning repeated patterns across these two dumps. Propose a
   > C-style struct definition and justify each field assignment."

4. **Iterate with cross-sample diffing.** When the LLM proposes a struct, verify it against
   a third sample. Feed the discrepancy back:
   > "Your struct predicts `numDrawables` at 0x18, but sample C has 0x00 at that offset yet
   > renders 47 drawables. What does this imply about the field layout?"

5. **Produce a hexpat pattern.** Once the struct is stable, ask the LLM to emit an ImHex
   `.hexpat` pattern, which you then validate visually in ImHex against the actual binary.

**What the LLM does well:** Recognizing pointer tables (an array of 4-byte little-endian values
where every value falls within the file size range), detecting length-prefixed string arrays,
and identifying alignment padding (runs of `0x00` at predictable boundaries).

**What requires human confirmation:** Any field whose semantic meaning cannot be inferred from
its byte pattern alone (e.g., distinguishing a bitmask from a small enum from a version tag
when all three look like `u8` in range 0–7).

---

## 2. Interpreting Obfuscated / Symbol-Stripped IL2CPP Dumps

**Applicable gap:** BeeByte-renamed method/field names in the IL2CPP dump; cross-version
symbol drift when SEGA updates the game.

### Workflow

1. **Run Il2CppDumper** on the decrypted `global-metadata.dat` + `il2cpp.so` pair to get
   `DummyDll/Assembly-CSharp.dll` and `script.json`.

2. **Load into dnSpy.** Navigate to a class whose name is still intact (BeeByte preserves class
   names in most builds). Copy the decompiled class body, including all renamed methods.

3. **Supply the LLM with context anchors:**
   - The class name and namespace (e.g., `Sekai.APIManager`)
   - Any string literals visible in the decompiled methods (these are not obfuscated)
   - Any method that calls a known Unity API (e.g., `UnityWebRequest.Post`)
   - The equivalent code from the reference open-source Unity project or from a clean older dump

4. **Ask the LLM to recover semantic names:**
   > "The following is a BeeByte-obfuscated C# class `Sekai.APIManager`. String literals and
   > Unity API calls are preserved. Match each method to its likely semantic name based on what
   > it does, and produce a rename map in the format `{obfuscated_name: semantic_name}`."

5. **Apply renames in dnSpy** using the generated map. Re-export the patched DLL for further
   analysis.

6. **Cross-version diffing.** When the game updates, run the same LLM prompt against the new
   dump, then diff the two rename maps to identify new/changed methods:
   > "Here are two rename maps from version 5.4.0 and 5.5.0 of `Sekai.APIManager`. Identify
   > methods that appear in 5.5.0 but not 5.4.0, and propose what new feature they likely
   > implement based on their call graph and string literals."

**What the LLM does well:** Matching string literal patterns (e.g., a method that logs
`"AssetBundleInfo"` and calls `MessagePack.Deserialize` is almost certainly the AB catalogue
fetch handler). It is also effective at recognizing Unity design patterns (Singleton `Instance`
properties, coroutine patterns, `OnEnable`/`OnDisable` lifecycle methods).

**What requires human confirmation:** The LLM can confabulate plausible-sounding names for
methods with no string literals and generic call graphs. Always verify renamed methods by
tracing a concrete execution path in a Frida session.

---

## 3. Generating Boilerplate Parsers from Partial Specs

**Applicable gap:** `VirtualLiveMessageData` inner schema, `ComplementInfoData` enum values,
`OtherRoomMessageData`/`OtherRoomActionData` msgpack field layout.

### Workflow

1. **Collect raw msgpack payloads.** From `rla2json` output, gather a corpus of
   `VirtualLiveMessageData` frames, grouping by `messageId`.

2. **Decode to Python dicts.** All msgpack payloads are already decoded to raw dicts in
   [`decode_streaming_data()`](../../sssekai/fmt/rla.py:401). Serialize 10–20 examples per
   `messageId` as pretty-printed JSON.

3. **Supply to LLM with IL2CPP class names:**
   > "The following JSON objects are decoded msgpack payloads for `messageId=3` from
   > `VirtualLiveMessageData` packets. The corresponding C# class is
   > `CP_BinarySerializer__Deserialize_OtherRoomActionData`. Using the field names and value
   > ranges visible in the samples, produce a typed Python `@dataclass` for this message type.
   > Include field docstrings explaining the apparent purpose of each field."

4. **Iterate over edge cases.** Feed the LLM samples where a field is absent (optional field)
   or has an unusual value, and ask it to update the dataclass with `Optional[T]` annotations.

5. **Wire up to a dispatch table.** Ask the LLM to generate the `messageId → class` dispatch
   dict and the deserialization helper:
   ```python
   MESSAGE_TYPES: dict[int, type] = {0: ChatMessage, 3: ActionData, ...}
   def parse_vlm(msg_id: int, data: dict): ...
   ```

6. **Validate with test cases.** Feed the generated parser a known-good RLA archive and assert
   that every `VirtualLiveMessageData` frame deserializes without `KeyError` or type mismatch.

**What the LLM does well:** Inferring field semantics from naming conventions (e.g., a field
that is always an integer in range 1–25 in a character-related message is likely a
`characterId`), generating `@dataclass` boilerplate, and writing the dispatch table.

---

## 4. Translating Japanese Technical Documentation

**Applicable gap:** The mos9527 archive post is in Chinese/Japanese. IL2CPP string literals
in the game are in Japanese. CriWare SDK documentation is partially Japanese-only.

### Workflow

1. **Paste the source text** (Chinese/Japanese blog post excerpt, SDK doc paragraph, or
   in-game log string) directly into the LLM prompt.

2. **Provide domain framing:**
   > "The following is a technical blog post in Chinese describing the IL2CPP metadata
   > obfuscation scheme in Project SEKAI. Translate it to English, preserving all technical
   > terms, code variable names, and offset values exactly. Use standard reverse engineering
   > terminology."

3. **Resolve ambiguous technical terms.** Japanese game RE uses specific jargon that may not
   translate cleanly. Ask the LLM:
   > "The author uses the term 実装 (jissou) in this context — are they referring to 'implementation'
   > as in 'code implementation' or 'deployment' as in 'runtime behavior'?"

4. **Extract structured data from prose.** The archive post describes the AB decryption scheme
   in prose with pseudocode. Ask the LLM to extract it as a formal struct definition or as
   Python pseudocode for direct comparison with [`decrypt_header_inplace()`](../../sssekai/crypto/AssetBundle.py:7).

**Important caveat:** LLMs occasionally mistranslate highly domain-specific Chinese/Japanese
reverse engineering terminology. Always cross-check numeric values (offsets, magic bytes, key
lengths) against the original source — these are unambiguous and should survive translation
intact.

---

## 5. Reasoning About Unknown Compression and Encoding Schemes

**Applicable gap:** The bitmask-compressed serialization in [`decode_streaming_data()`](../../sssekai/fmt/rla.py:118)
was reverse engineered from the IL2CPP class `CP_Serialize_SerializableValueSet`. Similar
schemes may exist in unreversed subsystems.

### Workflow

1. **Identify the entropy signature.** Use a tool like `binwalk -E` or a custom entropy plot
   to determine whether the unknown data is compressed (high entropy, near 8 bits/byte),
   encrypted (similarly high but flat), or partially structured (variable entropy suggesting
   a mix of literal and coded regions). Present the entropy graph description to the LLM.

2. **Describe the framing context:**
   > "This 487-byte blob appears at byte offset 0x1A in every `StatusData` RLA packet. The
   > preceding 4 bytes are a little-endian u32 that always equals `0x1A` (the offset itself,
   > suggesting it is a pointer). Entropy is ~6.2 bits/byte. The blob always ends with a
   > 2-byte little-endian u16. Propose candidate encoding schemes and the strongest evidence
   > for each."

3. **Test hypotheses with the LLM as a sounding board.** Feed it the actual bytes (hex) and
   ask it to check specific hypotheses:
   > "If this is a bitmask-prefixed variable-length integer array, where would the bitmask
   > end and the data begin given a 32-bit mask? Does the byte distribution at those positions
   > match what you'd expect for small integers in range 0–360 (degree values)?"

4. **Generate a fuzzing harness.** Once a candidate scheme is identified, ask the LLM to
   generate a Python fuzzer that mutates one byte at a time and checks whether the parse
   succeeds with the proposed scheme. This surfaces which byte positions are structural
   (mutation causes parse failure) vs. data (mutation succeeds but produces different values):
   ```python
   def fuzz_one(blob: bytes, parse_fn) -> list[int]:
       """Returns indices where single-byte mutation causes parse failure."""
   ```

---

## 6. Inferring Enum Values from Behavioral Observation

**Applicable gap:** `ComplementInfoData.infoType` values; `StatusData.liveState` enum;
`unk0`/`unk1` semantics.

### Workflow

1. **Build a correlation table.** From a large corpus of archived RLA frames, compute
   `(infoType, infoData_length, preceding_liveState, following_liveState)` tuples for every
   `ComplementInfoData` packet. Export as a CSV.

2. **Ask the LLM to identify clusters:**
   > "Here is a CSV of 847 ComplementInfoData packets from 12 different VirtualLive sessions.
   > Cluster the rows by `infoType` and describe what transition pattern each type appears to
   > signal, based on the surrounding `liveState` values and the `infoData` string content
   > (shown in column D as raw UTF-8). Propose C#-style enum names for each `infoType` value
   > you can identify."

3. **Validate with IL2CPP.** Use the LLM-proposed enum names to search for matching string
   literals in the IL2CPP dump (the game likely logs these transitions). If a match is found,
   the enum assignment is confirmed.

---

## 7. Writing Frida Hooks from Partial Knowledge

**Applicable gap:** API key rotation detection; capturing live shader uniform values;
mapping `shapeDatas` indices to blendshape names at runtime.

### Workflow

1. **Identify the target class and method** from the IL2CPP dump (e.g., `Sekai.APIManager`,
   method `get_Crypt`). The archive post already demonstrates this for the AES key extraction.

2. **Describe the hook goal to the LLM:**
   > "Using frida-il2cpp-bridge, write a TypeScript Frida script that:
   > 1. Locates the class `Sekai.CharacterController` in Assembly-CSharp.
   > 2. Hooks the method that receives `shapeDatas` from the RLA decoder (likely a setter or
   >    `Update` method that accepts a `float[]` parameter).
   > 3. Logs each call with a timestamp, the array length, and the first 10 values formatted
   >    as `index:value` pairs.
   > The existing working hook for APIManager.get_Crypt from the sssekai archive is attached
   > as reference for the frida-il2cpp-bridge call style."

3. **Supply the reference hook** from the archive post as a few-shot example. LLMs are
   significantly more accurate when given a working example of the target framework's API
   rather than generating from scratch.

4. **Iterate on type errors.** Frida TypeScript compilation errors are often about incorrect
   method return type casting. Paste the error back and ask the LLM to fix the type annotation.

---

## 8. Summary: LLM Capability Map for PJSK RE

| Task | LLM Effectiveness | Human bottleneck |
|---|---|---|
| Struct layout from hex | High — pattern recognition across aligned samples | Semantic meaning of inferred fields |
| BeeByte name recovery | High — string literal + call graph matching | Methods with no strings or generic signatures |
| Boilerplate parser generation | Very high — mechanical from typed spec | Spec completeness; edge case coverage |
| Japanese/Chinese translation | High — domain-specific technical content | Ambiguous jargon; numeric value verification |
| Compression/encoding hypothesis | Medium — good at suggesting candidates | Requires iterative experimental confirmation |
| Enum clustering from behavioral data | High — statistical pattern summarization | Ground-truth validation in IL2CPP |
| Frida hook authoring | High with few-shot examples | TypeScript type system; API version specifics |
| Shader SPIR-V/GLSL interpretation | Medium — can name uniform roles | Full pipeline state reconstruction |

The highest-leverage LLM application in this ecosystem is the **boilerplate generation loop**:
IL2CPP dump → LLM-generated Python dataclasses → integrated into the sssekai parser layer →
tested against real data. This loop can advance the `VirtualLiveMessageData` schema, the
`ComplementInfoData` enum, and the Timeline asset structure in parallel, requiring only that
someone captures representative binary samples and has access to the IL2CPP class dump.

---

*Index: [part1](./part1-crypto-protocol-gaps.md) · [part2](./part2-animation-rla-audio-gaps.md) · [part3](./part3-rendering-mesh-live2d-spine-gaps.md) · part4 (this file)*
