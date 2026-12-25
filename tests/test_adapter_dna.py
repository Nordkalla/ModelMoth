import unittest

import adapter_dna as ad
from model_fingerprint import Fingerprint


def fp(tensors):
    return Fingerprint(
        "synthetic",
        {
            key: {
                "shape": shape,
                "dtype": "F32"
            }
            for key, shape in tensors.items()
        }
    )


class AdapterTests(unittest.TestCase):

    def test_reconstruct_dimensions(self):
        targets, unresolved = ad.extract_targets(fp({
            "layer.lora_A.weight": [16, 3072],
            "layer.lora_B.weight": [9216, 16],
        }))

        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0]["shape"], [9216, 3072])
        self.assertEqual(targets[0]["rank"], 16)
        self.assertFalse(unresolved)

    def test_kohya(self):
        targets, _ = ad.extract_targets(fp({
            "lora_unet_double_blocks_0_img_attn_qkv.lora_down.weight":
                [16, 3072],
            "lora_unet_double_blocks_0_img_attn_qkv.lora_up.weight":
                [9216, 16],
        }))

        base = fp({
            "double_blocks.0.img_attn.qkv.weight":
                [9216, 3072],
        })

        result = ad.compare(targets, base)

        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["coverage"], 1)

    def test_peft(self):
        targets, _ = ad.extract_targets(fp({
            "base_model.model.transformer.block.lora_A.default.weight":
                [8, 128],
            "base_model.model.transformer.block.lora_B.default.weight":
                [256, 8],
        }))

        result = ad.compare(
            targets,
            fp({"block.weight": [256, 128]})
        )

        self.assertEqual(result["matched"], 1)

    def test_dimension_conflict(self):
        targets, _ = ad.extract_targets(fp({
            "block.lora_A.weight": [8, 128],
            "block.lora_B.weight": [256, 8],
        }))

        result = ad.compare(
            targets,
            fp({"block.weight": [512, 128]})
        )

        self.assertEqual(result["matched"], 0)
        self.assertEqual(result["conflicts"], 1)

    def test_missing_pair(self):
        targets, unresolved = ad.extract_targets(fp({
            "block.lora_A.weight": [8, 128],
        }))

        self.assertFalse(targets)
        self.assertEqual(len(unresolved), 1)

    def test_invalid_rank(self):
        targets, unresolved = ad.extract_targets(fp({
            "block.lora_A.weight": [8, 128],
            "block.lora_B.weight": [256, 16],
        }))

        self.assertFalse(targets)
        self.assertEqual(len(unresolved), 1)

    def test_convolution(self):
        targets, unresolved = ad.extract_targets(fp({
            "block.lora_down.weight": [8, 128, 3, 3],
            "block.lora_up.weight": [256, 8, 1, 1],
        }))

        self.assertEqual(
            targets[0]["shape"], [256, 128, 3, 3]
        )
        self.assertFalse(unresolved)

    def test_complex_convolution(self):
        targets, unresolved = ad.extract_targets(fp({
            "block.lora_down.weight": [8, 128, 3, 3],
            "block.lora_up.weight": [256, 8, 3, 3],
        }))

        self.assertFalse(targets)
        self.assertEqual(len(unresolved), 1)

    def test_sdxl_clip_mapping(self):
        self.assertEqual(
            ad.normalize(
                "lora_te1_text_model_encoder_layers_0_mlp_fc1"
            ),
            ad.normalize(
                "conditioner.embedders.0.transformer."
                "text_model.encoder.layers.0.mlp.fc1.weight"
            ),
        )

    def test_lycoris(self):
        result = ad.adapter_type(fp({
            "block.hada_w1_a": [16, 128],
            "block.hada_w2_a": [16, 128],
        }))

        self.assertEqual(result, "LoHa")


if __name__ == "__main__":
    unittest.main()
