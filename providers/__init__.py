"""Provider routing for ModelMoth."""

from urllib.parse import urlparse


def lookup(url):
    host = urlparse(url).hostname

    if host in {
        "huggingface.co", "www.huggingface.co"
    }:
        from .huggingface import lookup
        return lookup(url)

    if host in {
        "github.com", "www.github.com"
    }:
        from .github import lookup
        return lookup(url)

    raise ValueError(
        "Unsupported metadata provider. "
        "Civitai imports use the existing catalogue adapter."
    )


def supported_sources():
    return [
        "Civitai",
        "Hugging Face",
        "GitHub",
        "Local file"
    ]
