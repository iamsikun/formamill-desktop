# FormaMill portable previews

[中文使用说明](../README.md) · [English setup](../README.en.md) · [Preview 8 release](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview8)

Both downloads are Preview 8, built from [its tag](https://github.com/iamsikun/formamill-desktop/tree/v0.1.0-preview8). Preview 8 corrects two faults in Preview 7: photographing drilled boards could lock a project until it was reopened, and an agent's request could stay hidden outside Design and Check. Preview 7 added realistic materials and light, corner and mixed cabinets, drilling and nesting. It has no built-in AI: your own agent connects via MCP. The Mac app needs macOS 14.
Each includes FreeCAD 1.1.4, the matching Python runtime, the renderer, an illustrated manual, licenses, a source offer and a build record in `metadata/build-info.json`.
Use the **SHA256SUMS.txt attached to each release** to check its file.

Previews 1 to 4 are no longer offered. The repository history was rebuilt on 28 December 2026, which gave its commits new IDs. Previews 6 to 8 were built afterwards and each names its own tag's commit. Preview 5 names the earlier ID; the files are the same:

| Package | Commit named in the package | Same files in this repository |
| --- | --- | --- |
| Preview 5 | `2661238f4ff7044ff53e721c6682b9c420294cff` | `8c2f489e6f0254da3d6b32c610cc3fad61ed984b` |

## Space and compatibility

| Package | Download | Unpacked | Test coverage |
| --- | ---: | ---: | --- |
| Windows x64, Preview 8 | 275 MB | 622 MB in 4,453 files, less once compressed | Automated acceptance workflow on one Windows 11 PC. Windows 10 version 1809 or later is a trial target. |
| Apple silicon Mac, Preview 8 | 222 MB | 693 MB in 4,710 files | Tested on an Apple silicon Mac mini. The launcher declares macOS 14 as its minimum. Older macOS versions have not been tested. |

- Both systems use NumPy 2.3.5, on Windows to retain the older [CPU baseline](https://numpy.org/doc/stable/release/2.4.0-notes.html#modulate-dispatched-x86-cpu-features). See the [Qt 6.8 platform matrix](https://doc.qt.io/qt-6.8/supported-platforms.html) for the Windows version target. Other dependencies, graphics drivers and older CPUs can still affect compatibility.
- Space on disk varies with the drive's allocation unit size. Budget 2 GB free for the Windows download and extraction, plus room for projects. Avoid reformatting drives that contain files.
- `Launch-Low-Space.cmd` uses a sibling `FormaMill-Data` folder for worker temporary files and saved output. It limits concurrent outputs to one, requests one thread from OpenBLAS and OpenMP and suppresses shortcuts. The normal launcher uses the Windows profile for outputs. Use the same launcher to see previously generated files.
- Keep projects outside the program directory. Windows still uses local profile storage for settings and proposal receipts. Treat a removable drive with design files and exports as private.
- The Mac wrapper is ad-hoc signed and unnotarized. The bundled FreeCAD app retains its upstream signature. The scalar renderer reads raw RGB and sample weights to avoid a JIT conversion in the signed Python process.

## One foundation for Windows and macOS

Both apps run the same FormaMill source on the same official FreeCAD 1.1.4 release. The two FreeCAD builds list 222 libraries in common. 218 have the same version, including Qt 6.8.3, OpenCascade 7.8.1, Coin 4.0.3, VTK 9.3.1 and Python 3.11.14. The four that differ (CalculiX, libclang, libintl, SVT-AV1) are not used by FormaMill's code.

Up to Preview 4 they were packaged differently: Windows shipped a reduced engine and macOS shipped all of FreeCAD. Since Preview 5 they share this too:

- `tools/slim_package.py` holds one list of workbenches, Qt modules and Python packages for both systems. A small `Layout` per system says where its FreeCAD build keeps them. Add something to the list and both systems get it.
- `tools/stage_render_runtime.py` picks the same renderer files for both.
- `uv.lock` installs one version of every library on both. Up to Preview 4 NumPy was 2.3.5 on Windows and 2.4.6 on macOS.
- The app folders match: `engine/`, `site/` and `root/`, inside `FormaMill.app/Contents/Resources` on a Mac.
- Tests fail if the two systems would ship different contents or library versions.

What has to differ: the compiled files themselves, the launcher, the window and font integration of Qt, and the graphics variant of the renderer (CUDA on Windows, Metal on macOS).

| macOS package | Preview 4 | Preview 5 |
| --- | ---: | ---: |
| Disk image | 875 MB | 237 MB |
| Installed app | 2.9 GB in 37,900 files | 0.7 GB in 4,700 files |
| Start to a ready window, median of 7 | 1.52 s | 0.88 s |
| Memory after start | 700 MB | 323 MB |
| Start of a background worker | 0.73 s | 0.25 s |

The start and memory rows were measured on the Mac mini with the same FormaMill code and only the engine exchanged. The worker row compares with Preview 2.

Every native engine file keeps the FreeCAD project's own signature, and the release check verifies each one. It also starts the assistant connection and the renderer from the finished disk image. `--full-engine` still builds the complete engine for either system.

### Since Preview 6

- The Mac app needs macOS 14. From that version NumPy uses Apple's own maths library. The NumPy 2.3.5 build for older systems, which Preview 5 shipped, multiplies single precision numbers wrongly on an Apple M6, without an error. Most of FormaMill's own calculations use double precision, which is right.
- Photos use the graphics chip. Mitsuba then writes a little machine code for itself, which macOS forbids FreeCAD's signed Python. `photo-python` is a copy of that Python, signed with the FormaMill app and allowed to do so. Only the photo worker uses it. FreeCAD's own files are unchanged.
- The release check starts the photo worker from the finished disk image, loads a sky and multiplies two small matrices.

## How the Windows package got smaller

`tools/slim_package.py` reduces the package after staging. It was called `tools/slim_windows.py` in Preview 3 and 4.

| | Preview 2 | Preview 3 to 5 |
| --- | ---: | ---: |
| ZIP | 861 MB | 286 MB |
| Extracted | 2,567 MB in 40,305 files | 631 MB in 4,410 files |
| Extracted, after `Launch-Low-Space.cmd` compresses the folder (NTFS) | not available | 290 MB on disk |

- The engine keeps the modelling core and these workbenches: Assembly, Draft, Import, Inspection, Material, Measure, Mesh, Part, Part Design, Points, Sketcher, Spreadsheet, Surface and TechDraw. FormaMill's own window uses no others.
- On both systems, CAD tools mode no longer offers FEM, CAM, BIM, OpenSCAD, Robot, Reverse Engineering, the Addon Manager or the web browser. The shaft-calculation wizard in Part Design needs the plotting library and is also gone. Macros that import matplotlib, SciPy, pandas or VTK need the full build: add `--full-engine` to the packaging command.
- Every kept `.dll`, `.pyd` and `.exe` is byte-for-byte upstream. `metadata/slim-package.json` lists them with SHA-256 digests, and the release check compares each one and confirms that every DLL they load is in the package or part of Windows.
- Python modules ship compiled, in a form that does not depend on file times. Preview 2 carried bytecode that any ZIP extraction invalidates, so each start compiled the engine's Python code again.
- Previews 6 to 8 are a little smaller again: see [Space and compatibility](#space-and-compatibility).
- `Launch-Low-Space.cmd` asks Windows to compress the app folder once with `compact /exe:lzx`. On drives that are not NTFS nothing changes. Undo it with `compact /u /s /exe:lzx` inside the folder.

Checked on Windows 11 from a freshly extracted ZIP, in a folder whose name has a space and Chinese characters: the packaged acceptance workflow (start, edit, undo and redo, save and reopen, export, SKP import, render) passes through `Launch-FormaMill.cmd` and through `Launch-Low-Space.cmd`, before and after the folder is compressed. The app ran without a visible desktop. Windows 10 and older graphics hardware are untested.

## Verification of Preview 8

- 1,024 tests passed on the Mac mini and 6 were skipped. On one Windows 11 PC 1,019 passed and 7 were skipped.
- In the real app a drilled cabinet was photographed and then edited, undone and checked. An agent's request was answered from the Projects, Quote and Make pages.
- Both packages passed the release check, the acceptance workflow and a scripted client connection.

## Verification of Preview 7

- 1,022 tests passed on the Mac mini and 6 were skipped. On one Windows 11 PC 1,017 passed and 7 were skipped.
- Both packages were built from the official FreeCAD 1.1.4 downloads and passed the release check against the same clean source commit.
- The packaged acceptance workflow (start, edit, undo and redo, save and reopen, export, SKP import, render) passed on the Mac mini and on the Windows 11 PC, from a folder whose name has a space and Chinese characters.
- In both packaged apps the material picker, a person's own material, photos of a SketchUp file and a tour were tried.
- No agent was asked to make a material in a live conversation. The commands have tests. Real phones, older macOS versions, other Macs, Windows 10, older PCs and NVIDIA cards with less than 24 GB are untested.

## Verification of Preview 6

- 937 tests passed on the Mac mini and 6 were skipped. On one Windows 11 PC 931 passed and 12 were skipped.
- Both packages were built from the official FreeCAD 1.1.4 downloads and passed the release check against the same clean source commit.
- The packaged acceptance workflow (start, edit, undo and redo, save and reopen, export, SKP import, render) passed on the Mac mini and on the Windows 11 PC, there from a folder whose name has a space and Chinese characters.
- In both packaged apps the new windows made a tour, a page for a phone, the nine looks, a photo to relight and photos of a SketchUp file.
- The page for a phone was opened on the same computer only. It has not been tried on a real iPhone or Android phone. Older macOS versions, other Macs, Windows 10 and older PCs are untested.

## Verification of Preview 5

- 901 tests passed on the Mac mini and 6 were skipped.
- Both packages were built from the official FreeCAD 1.1.4 downloads and passed the release check against the same clean source commit.
- The packaged acceptance workflow (start, edit, undo and redo, save and reopen, export, SKP import, render) passed on the Mac mini and on one Windows 11 PC, from a folder whose name has a space and Chinese characters.
- Older macOS versions, other Macs, Windows 10 and older PCs are untested.

## Verification of Preview 4

- 892 tests passed on the Mac mini and 6 were skipped.
- Both packages passed the release check against the same clean source commit. The Windows package reuses the engine from Preview 3. Each of its 1,489 uncompiled engine files matches the official FreeCAD 1.1.4 build. Preview 3 left the source archive out of `metadata/upstream-inventory.json`, and Preview 4 records it again.
- The packaged acceptance workflow passed on the Mac mini and on one Windows 11 PC, from a folder whose name has a space and Chinese characters.
- In both packaged apps, OBJ, STL and GLB files imported through the dialogs, a broken file was refused without changing the project, and undo restored the original.
- The Realistic view was checked on the Mac mini, and on Windows with a software graphics driver. It has not been seen on a Windows graphics card, on Windows 10 or on an older PC.

## Verification of Preview 2 on the Mac mini

- 680 tests passed. Six Windows-only launcher tests and one test requiring a private SketchUp file were skipped.
- Both archives matched all 102 Python source files, the lockfile digest and the same clean source commit. The build checks the assistant resources, rendering libraries, source offer and notices.
- Windows verification covered ZIP integrity, a pinned tree of 35,582 engine files, 168 x64 native library and extension headers, and the launcher scripts. The longest relative path is 153 characters.
- The packaged Mac app opened the sample from the Start page, changed 600 mm to 650 mm, undid and redid the edit, saved a project in a path with Chinese characters, reopened it at 650 mm and produced a five-board reference ZIP and three rendered views. Its signature verified again after exit.

## Rebuild on macOS

Start in a clean Git checkout with uv. Get the two named files from [FreeCAD's official 1.1.4 assets](https://github.com/FreeCAD/FreeCAD/releases/expanded_assets/1.1.4). Each build checks the upstream SHA-256 before extraction. Set `FORMAMILL_SOURCE_CONTACT` to your distribution's source contact if redistributing independently.

```sh
uv run --frozen --extra mcp python -m pytest -q
uv run --frozen python -m tools.package_portable Windows-x64 /path/to/FreeCAD_1.1.4-Windows-x86_64-py311.7z artifacts/release/portable
uv run --frozen python -m tools.package_portable macOS-arm64 /path/to/FreeCAD_1.1.4-macOS-arm64-py311.dmg artifacts/release/portable
uv run --frozen python -m tools.verify_release_archives artifacts/release/portable --portable --assistant --commit "$(git rev-parse HEAD)"
```

Each command stages and verifies one package before replacing a previous build. To repeat verification for a single package, add `--platform Windows-x64` or `--platform macOS-arm64` to the last command. For a local experiment, `--allow-dirty` permits a checkout with uncommitted changes and marks the package accordingly.
