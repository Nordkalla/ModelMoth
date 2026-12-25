<p align="center">
  <img src="https://github.com/Nordkalla/ModelMoth/blob/main/assets/mascot.png?raw=true" width="128" alt="Christmas Moth">
</p>

<h1 align="center">ModelMoth</h1>

<p align="center"><i>An illuminated library of latent magic.</i></p>


[![License: PolyForm Noncommercial](https://img.shields.io/badge/License-PolyForm%20Noncommercial-7C946B.svg)](LICENSE)



ModelMoth is a local-first desktop application for organising,
discovering, documenting and sharing generative models used in ComfyUI.

Built with Python and PySide6, ModelMoth combines practical model
management with a warm, botanical-inspired interface.

## Features

### Model library

- Import model metadata directly from Civitai.
- Organise models by base architecture and version.
- Preserve creator descriptions and usage instructions.
- Search and filter the model catalogue.
- Identify installed models through SHA-256 hash matching.
- Discover supported local models through Civitai.

### ComfyUI integration

- Discover configured ComfyUI model directories.
- Inspect downloaded safetensors files.
- Preview installation destinations before moving files.
- Detect duplicate downloads.
- Organise LoRAs by compatible base architecture.

### Illustrated field guide

- Browse creator and community example images.
- Cache gallery illustrations locally.
- Inspect published generation metadata.
- Copy prompts and generation settings.
- Collect favourite illustrations across models.

### Card Workshop

Create collectible, shareable model cards using cached gallery artwork.

- Model cards
- Generation recipe cards
- Multi-image showcase cards
- Five visual themes
- Live previews
- Custom titles and usage notes
- Creator attribution
- QR codes linking to exact Civitai model versions
- High-resolution PNG exports
- Image clipboard support

### AI-friendly documentation

Export model information and generation recipes as Markdown or JSON
for use with AI assistants and other local development tools.

## Installation

ModelMoth is currently developed and tested on macOS.

Python 3.13 is recommended.

Clone the repository:

    git clone https://github.com/Nordkalla/ModelMoth.git
    cd LoRALoom

Create a virtual environment:

    python3 -m venv .venv
    source .venv/bin/activate

Install dependencies:

    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

Launch the desktop application:

    python desktop.py

## Optional Civitai authentication

For API requests requiring authentication, set your own API key
as an environment variable:

    export CIVITAI_API_KEY="your-api-key"

Never commit API keys to the repository.

## Command-line interface

    python loom.py --help
    python loom.py list
    python loom.py list --installed
    python loom.py search botanical
    python loom.py export --format md
    python discover.py

## Privacy

Your catalogue, cached gallery images, favourites, generated cards,
local model files and personal configuration remain outside version control.

ModelMoth contacts Civitai when retrieving model metadata,
discovering models by hash or downloading gallery illustrations.

## Model safety

ModelMoth is intended for local model catalogue management.

Model files should only be obtained from trusted sources.
Metadata and hash matching do not establish that a model is safe.

## Compatibility

ModelMoth is under active development.

macOS is the initial development platform. Other operating systems
may require changes to ComfyUI path discovery and desktop integration.

## Attribution

ModelMoth does not claim ownership of third-party models,
creator descriptions or gallery illustrations.

Models and artwork remain subject to their respective creators'
licensing and distribution terms.

## License

ModelMoth is source-available under the
[PolyForm Noncommercial License 1.0.0](LICENSE).

Personal and other permitted noncommercial use, modification,
and redistribution are welcome, subject to the license terms.

Commercial use is not granted under this license.
For separate commercial licensing permission, contact Nordkalla.

Third-party dependencies, models and artwork retain their
respective licenses.


## ModelMoth development status

ModelMoth is the successor to LoRALoom, expanding the
original LoRA library into a multi-source model catalogue
for ComfyUI.

Current capabilities include:

- Civitai, Hugging Face and GitHub metadata providers.
- Extensible model type registry.
- Safe safetensors header inspection.
- Published SHA256 matching.
- Provider-independent catalogue identities.
- Personal notes, ratings and generation galleries.
- Model-type and architecture-based library navigation.

Universal installation and dependency management remain
under active development.

Existing LoRALoom libraries retain their database and
catalogue identities.
