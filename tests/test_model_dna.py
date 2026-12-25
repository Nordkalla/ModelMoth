import unittest

import model_dna
from model_fingerprint import Fingerprint


def fp(tensors):
    return Fingerprint(
        "synthetic",
        {
            key: {"shape": shape, "dtype": "F32"}
            for key, shape in tensors.items()
        }
    )


class DNARecognitionTests(unittest.TestCase):

    def check(self, tensors, expected):
        result = model_dna.identify(fp(tensors))

        self.assertEqual(
            result["status"], "identified", result
        )

        self.assertEqual(
            result["id"], expected, result
        )

    def test_flux1(self):
        self.check({
            "img_in.weight": [3072, 64],
            "txt_in.weight": [3072, 4096],
            "double_blocks.0.img_attn.qkv.weight": [9216, 3072],
            "single_blocks.0.linear1.weight": [21504, 3072],
        }, "flux1")

    def test_flux2_klein(self):
        self.check({
            "img_in.weight": [3072, 128],
            "txt_in.weight": [3072, 7680],
            "double_stream_modulation_img.lin.weight": [18432, 3072],
            "double_blocks.0.attn.weight": [3072, 3072],
            "single_blocks.0.linear1.weight": [3072, 3072],
        }, "flux2_klein_4b")

    def test_wrong_flux_dimensions(self):
        result = model_dna.identify(fp({
            "img_in.weight": [3072, 64],
            "txt_in.weight": [3072, 3584],
            "double_blocks.0.attn.weight": [3072, 3072],
            "single_blocks.0.linear1.weight": [3072, 3072],
        }))

        self.assertEqual(result["status"], "unknown")

    def test_wan(self):
        self.check({
            "blocks.0.self_attn.q.weight": [1536, 1536],
            "patch_embedding.weight": [1536, 16, 1, 2, 2],
            "text_embedding.0.weight": [1536, 4096],
            "time_embedding.0.weight": [1536, 256],
        }, "wan_candidate")

    def test_hunyuan_video(self):
        self.check({
            "txt_in.individual_token_refiner.blocks.0.norm1.weight": [3072],
            "double_blocks.0.attn.weight": [3072, 3072],
            "img_in.weight": [3072, 16, 1, 2, 2],
        }, "hunyuan_video")

    def test_auraflow(self):
        self.check({
            "double_layers.0.attn.w1q.weight": [3072, 3072],
            "single_layers.0.attn.weight": [3072, 3072],
        }, "auraflow")

    def test_sam(self):
        self.check({
            "image_encoder.patch_embed.proj.weight": [768, 3, 16, 16],
            "prompt_encoder.not_a_point_embed.weight": [1, 256],
            "mask_decoder.iou_token.weight": [1, 256],
        }, "sam")

    def test_sam2(self):
        self.check({
            "image_encoder.trunk.blocks.0.attn.qkv.weight": [288, 96],
            "memory_attention.layers.0.linear1.weight": [2048, 256],
            "memory_encoder.out_proj.weight": [64, 256, 1, 1],
            "sam_mask_decoder.iou_token.weight": [1, 256],
        }, "sam2")

    def test_rrdbnet(self):
        self.check({
            "conv_first.weight": [64, 3, 3, 3],
            "body.0.rdb1.conv1.weight": [32, 64, 3, 3],
            "conv_last.weight": [3, 64, 3, 3],
        }, "rrdbnet")

    def test_unknown(self):
        result = model_dna.identify(fp({
            "alien.goblin_attention.weight": [64, 64],
            "mysterious_acorn_encoder.weight": [128, 64],
        }))

        self.assertEqual(result["status"], "unknown")

    def test_ambiguity(self):
        result = model_dna.identify(fp({
            "image_encoder.patch_embed.proj.weight": [768, 3, 16, 16],
            "prompt_encoder.embedding.weight": [1, 256],
            "mask_decoder.iou_token.weight": [1, 256],
            "image_proj.proj_in.weight": [128, 128],
            "ip_adapter.1.to_k_ip.weight": [128, 128],
            "ip_adapter.1.to_v_ip.weight": [128, 128],
        }))

        self.assertEqual(result["status"], "ambiguous")


if __name__ == "__main__":
    unittest.main()
