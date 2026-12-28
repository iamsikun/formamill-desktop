# Third-party software

The FormaMill source license applies to our source. The upstream programs and packages retain their respective licenses. Customer inputs and derived scenes are private and are excluded from redistribution.

| Component | Pinned source | License and distribution |
|---|---|---|
| FreeCAD | [1.1.4, 4fd3bf320d9566a27e60069fc8387448aaa3a094](https://github.com/FreeCAD/FreeCAD/tree/4fd3bf320d9566a27e60069fc8387448aaa3a094) | LGPL family per upstream source and app package, with component notices in the upstream package. FormaMill uses unmodified Part/OCCT, transactions, FreeCAD file storage and the native viewport. The Windows and macOS packages ship selected files of the upstream builds, with unchanged native files and compiled Python modules. The redistributed installer is covered by the same `SOURCE-OFFER.txt`. |
| OpenSKP | [1.5.0, c98561147ea502c6d4d53a257fa4581d0c6cde1d](https://github.com/iamahsanmehmood/openskp/tree/c98561147ea502c6d4d53a257fa4581d0c6cde1d) | MIT. Retain wheel dist-info licenses. |
| Mitsuba 3 | [3.9.1](https://pypi.org/project/mitsuba/3.9.1/) | BSD-3-Clause. Retain the wheel license and accompanying third-party notices. The desktop ships the RGB runtime subset with the CPU variant, and the CUDA variant on Windows or the Metal variant on macOS. |
| Dr.Jit | [1.5.0](https://pypi.org/project/drjit/1.5.0/) | BSD-3-Clause. Retain the wheel license. |
| Manifold | [3.5.5](https://pypi.org/project/manifold3d/3.5.5/) | Apache-2.0. Solid geometry, fillets and Boolean operations. |
| pyoidn and Intel Open Image Denoise | [pyoidn 2.5.1.0](https://pypi.org/project/pyoidn/2.5.1.0/) and [OIDN 2.5.1](https://github.com/RenderKit/oidn/tree/v2.5.1) | MIT wrapper. OIDN is Apache-2.0. The package includes the [license](docs/licenses/OIDN-LICENSE.txt) and [upstream component notices](docs/licenses/OIDN-THIRD-PARTY.txt). |
| IngeTrazo | [0.6.1, ffc7187bbaf8222ea5f5f19e33f6c4ed81ad4ad5](https://github.com/ingelibre/ingetrazo/tree/ffc7187bbaf8222ea5f5f19e33f6c4ed81ad4ad5) | GPL-3.0-or-later. Separate evaluation only. |
| Model Context Protocol Python SDK | [2.3.0](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0) | MIT. The desktop package carries the SDK in its connector worker and retains the distribution notices for transitive dependencies. |
| ezdxf, reportlab, qrcode, Pillow and other Python packages | `uv.lock` records exact versions and artifact hashes | Preserve package metadata and license files. The per-platform Python SBOM is generated from the actual packaged site directory. |
| Qwen3 4B local evaluation | [Ollama Qwen3 distribution](https://ollama.com/library/qwen3), full GGUF hash in the trial record | Apache-2.0 for model; [llama.cpp](https://github.com/ggml-org/llama.cpp) MIT. Optional evaluation dependency. The installer does not include model weights. |

## Photography assets

The following unmodified 1K colour and roughness maps are included in `formamill/render/assets`.

- [Oak Veneer 01](https://polyhaven.com/a/oak_veneer_01), [Walnut Veneer](https://polyhaven.com/a/walnut_veneer), [Wooden Floor 02](https://polyhaven.com/a/wooden_floor_02) and [Herringbone Parquet](https://polyhaven.com/a/herringbone_parquet) are [Poly Haven CC0 assets](https://polyhaven.com/license).
- [Marble 005](https://ambientcg.com/view?id=Marble005) is an [ambientCG CC0 asset](https://docs.ambientcg.com/license/).

The courtyard, persimmon print and two empty room plates (salon and hills) are original AI-generated set dressing. The four preset thumbnails are renders of synthetic FormaMill examples. See [the rendering guide](docs/rendering.md) for the prompts and use of local imagery. Customer projects, customer textures and competitor imagery are excluded. Blender is only used by the historical comparison scripts in the development checkout.
