import json
import struct
import tempfile
import unittest
from pathlib import Path

import classifier
import architecture_registry


def fixture(folder, name, keys):
    header = {}

    for index, key in enumerate(keys):
        header[key] = {
            "dtype": "F32",
            "shape": [1],
            "data_offsets": [
                index * 4,
                index * 4 + 4
            ]
        }

    raw = json.dumps(header).encode()
    raw += b" " * ((-len(raw)) % 8)

    path = Path(folder) / name

    path.write_bytes(
        struct.pack("<Q", len(raw))
        + raw
        + b"\x00" * (len(keys) * 4)
    )

    return path


BIREFNET = [
    "bb.layers.0.blocks.0.attn.qkv.weight",
    "decoder.decoder_block1.conv_in.weight",
    "decoder.gdt_convs_2.0.weight",
    "squeeze_module.0.conv_in.weight",
    "decoder.conv_out1.0.weight",
]

IPADAPTER = [
    "image_proj.proj_in.weight",
    "image_proj.proj_out.weight",
    "ip_adapter.1.to_k_ip.weight",
    "ip_adapter.1.to_v_ip.weight",
]

ZIMAGE = [
    "context_refiner.0.attention.weight",
    "noise_refiner.0.attention.weight",
    "cap_embedder.0.weight",
]

VAE = [
    "encoder.conv_in.weight",
    "encoder.down.0.block.0.conv1.weight",
    "decoder.up.0.block.0.conv1.weight",
    "decoder.conv_out.weight",
]


class ArchitectureTests(unittest.TestCase):

    def classify(self, keys, name="unknown.safetensors"):
        with tempfile.TemporaryDirectory() as folder:
            path = fixture(folder, name, keys)
            return classifier.classify(path)

    def test_birefnet(self):
        result = self.classify(BIREFNET)
        self.assertEqual(
            result["kind"], "background_removal"
        )

    def test_birefnet_misleading_filename(self):
        result = self.classify(
            BIREFNET, "definitely_a_vae.safetensors"
        )
        self.assertEqual(
            result["kind"], "background_removal"
        )

    def test_ipadapter(self):
        result = self.classify(IPADAPTER)
        self.assertEqual(result["kind"], "ipadapter")

    def test_ipadapter_misleading_filename(self):
        result = self.classify(
            IPADAPTER, "random_lora.safetensors"
        )
        self.assertEqual(result["kind"], "ipadapter")

    def test_zimage(self):
        result = self.classify(ZIMAGE)
        self.assertEqual(
            result["kind"], "diffusion_model"
        )
        self.assertEqual(result["family"], "Z-Image")

    def test_vae(self):
        result = self.classify(VAE)
        self.assertEqual(result["kind"], "vae")

    def test_unknown_decoder_is_not_vae(self):
        result = self.classify([
            "decoder.conv_out.weight",
            "backbone.layer.0.weight",
        ])
        self.assertIsNone(result["kind"])

    def test_unknown_architecture(self):
        result = self.classify([
            "unusual_module.0.weight",
            "alien_attention.weight",
        ])
        self.assertIsNone(result["kind"])

    def test_partial_ipadapter_signature(self):
        result = self.classify([
            "image_proj.proj_in.weight",
            "ip_adapter.1.to_k_ip.weight",
        ])
        self.assertIsNone(result["kind"])

    def test_ambiguous_architecture(self):
        result = self.classify(BIREFNET + IPADAPTER)
        self.assertIsNone(result["kind"])
        self.assertEqual(
            result["confidence"], "Unknown"
        )

    def test_filename_is_not_structural_evidence(self):
        result = self.classify(
            ["unusual_module.weight"],
            "vae.safetensors"
        )
        self.assertEqual(result["confidence"], "Low")

    def test_incomplete_download(self):
        with tempfile.TemporaryDirectory() as folder:
            path = fixture(
                folder, "broken.safetensors", VAE
            )
            path.write_bytes(path.read_bytes()[:-2])

            result = classifier.classify(path)
            self.assertFalse(result["complete"])


if __name__ == "__main__":
    unittest.main()
