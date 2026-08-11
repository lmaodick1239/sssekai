# sssekai

Command-line tool (w/Python API support) for Project SEKAI (JP: プロジェクトセカイ カラフルステージ！ feat.初音ミク) game assets.

This is a fork of the original (now archived) [mos9527/sssekai](https://github.com/mos9527/sssekai).

# Installing & Updating

Python >=3.10 is required to run this tool.

```bash
pip install -U git+https://github.com/YangTheParrot/sssekai
```

## Optional extras

| Extra      | Installs                                            | Needed for                                   |
| ---------- | ---------------------------------------------------- | --------------------------------------------- |
| `gui`      | [GooeyEx](https://github.com/mos9527/GooeyEx/)       | The `sssekai-gui` graphical front-end         |
| `il2cpp`   | [lief](https://github.com/lief-project/LIEF)         | The `il2cpp` subcommand                       |
| `criware`  | [PyCriCodecsEx](https://github.com/mos9527/PyCriCodecsEx) | Decoding CriWare USM/HCA audio-video formats |

Install one or more extras with:

```bash
pip install -U "sssekai[gui]"
pip install -U "sssekai[gui,il2cpp,criware]"
```

## Using the GUI version

Once the `gui` extra is installed, launch the GUI with:

```bash
sssekai-gui
```

The GUI mirrors every feature of the CLI - it's built from the same argument parser, just rendered as a form.

# Quickstart

```bash
# See all available subcommands
sssekai -h

# See help for a specific subcommand
sssekai abcache -h

# Download the asset metadata cache (needed by most other subcommands)
sssekai abcache --db ~/.sssekai/abcache.db \
    --app-region jp --app-version <version> --app-appHash <hash>

# Browse/download cached assets over HTTP
sssekai abserve --db ~/.sssekai/abcache.db --host 0.0.0.0 --port 3939
```

See [Documentation](#documentation) below for the full command reference, asset path guide, and troubleshooting tips.

# Documentation
Full documentation, including a complete CLI reference for every subcommand, the in-game asset path guide, and troubleshooting steps, lives on the [wiki page](https://github.com/YangTheParrot/sssekai/wiki).

# See Also
- https://github.com/mos9527/sssekai_blender_io
- https://github.com/mos9527/sssekai (original, archived, upstream repo)

# License
MIT

# References
- https://github.com/K0lb3/UnityPy
- https://mos9527.github.io/tags/project-sekai/
