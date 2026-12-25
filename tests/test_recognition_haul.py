
import json
import unittest
from pathlib import Path

import extended_dna


class RecognitionHaulTests(unittest.TestCase):

    def test_structural_recognition_regression(self):
        path = (
            Path(__file__).parent
            / "fixtures"
            / "recognition_haul.json"
        )

        records = json.loads(path.read_text())

        self.assertGreaterEqual(len(records), 36)

        for row in records:
            with self.subTest(specimen=row["id"]):
                result = extended_dna.enrich(
                    row["input"], row["tensors"]
                )

                for key, expected in row["expected"].items():
                    self.assertEqual(
                        result.get(key), expected
                    )

    def test_incomplete_model_not_promoted(self):
        original = {
            "kind": None,
            "family": "Unknown",
            "complete": False,
        }

        result = extended_dna.enrich(original, {})

        self.assertEqual(result, original)

    def test_empty_fingerprint(self):
        self.assertIsNone(extended_dna.identify({}))
