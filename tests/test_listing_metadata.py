import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("listing_check", ROOT / "scripts/check_listing_metadata.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class ListingValidationTests(unittest.TestCase):
    def setUp(self):
        self.manifest_path = next((ROOT / "listings/prepared").glob("*/manifest.json"))
        self.manifest = checker.read_json(self.manifest_path)
        self.project = copy.deepcopy(self.manifest["projects"][0])

    def test_prepared_package(self):
        self.assertEqual(checker.validate_manifest(self.manifest_path), self.manifest["projectCount"])

    def test_mismatched_receipt_is_rejected(self):
        self.project["settlementExamples"][0]["explorer"] = "https://basescan.org/tx/0x" + "0" * 64
        with self.assertRaisesRegex(ValueError, "Explorer link must match"):
            checker.validate_project(self.project)

    def test_private_url_is_rejected(self):
        self.project["website"] = "https://example.com/?access_token=private"
        with self.assertRaisesRegex(ValueError, "private URL parameters"):
            checker.validate_project(self.project)

    def test_unreviewed_network_expansion_is_rejected(self):
        self.project["networks"].append("Solana")
        with self.assertRaisesRegex(ValueError, "Base-only"):
            checker.validate_project(self.project)

    def test_premature_publication_claim_is_rejected(self):
        self.project["publication"]["status"] = "published"
        with self.assertRaisesRegex(ValueError, "must not claim website publication"):
            checker.validate_project(self.project)

    def test_duplicate_json_key_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            json.loads('{"name":"first","name":"second"}', object_pairs_hook=checker.unique_object)

    def test_duplicate_batch_member_is_rejected(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["batches"][0]["projects"].append(manifest["batches"][0]["projects"][0])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "each project once"):
                checker.validate_manifest(path)

    def test_malformed_project_sections_are_rejected_cleanly(self):
        for field in ("approval", "x402scan", "publication"):
            for value in (None, [], "invalid"):
                with self.subTest(field=field, value=value):
                    project = copy.deepcopy(self.project)
                    project[field] = value
                    with self.assertRaisesRegex(ValueError, "object required"):
                        checker.validate_project(project)
        for field in ("paymentAddresses", "settlementExamples"):
            for value in (None, {}, [None], ["invalid"]):
                with self.subTest(field=field, value=value):
                    project = copy.deepcopy(self.project)
                    project[field] = value
                    with self.assertRaises(ValueError):
                        checker.validate_project(project)

    def test_invalid_server_uuid_is_rejected(self):
        self.project["x402scan"]["profile"] = "https://www.x402scan.com/server/" + "-" * 36
        with self.assertRaisesRegex(ValueError, "Exact x402scan"):
            checker.validate_project(self.project)

    def test_approval_must_belong_to_the_submitted_conversation(self):
        self.project["approval"]["decisionUrl"] = (
            "https://github.com/X402blockchains/x402-registry/pull/999999#issuecomment-123")
        with self.assertRaisesRegex(ValueError, "same submission"):
            checker.validate_project(self.project)

    def test_approval_requires_a_real_comment_or_review_anchor(self):
        for anchor in ("issuecomment-", "issuecomment-example", "pullrequestreview-0", "other-123"):
            with self.subTest(anchor=anchor):
                project = copy.deepcopy(self.project)
                project["approval"]["decisionUrl"] = project["approval"]["submissionUrl"] + "#" + anchor
                with self.assertRaisesRegex(ValueError, "recorded maintainer decision"):
                    checker.validate_project(project)

    def test_repository_homepage_is_not_a_submission(self):
        self.project["approval"]["submissionUrl"] = "https://github.com/X402blockchains/x402-registry"
        with self.assertRaisesRegex(ValueError, "issue or pull request"):
            checker.validate_project(self.project)

    def test_issue_comment_approval_is_supported(self):
        self.project["approval"]["submissionUrl"] = "https://github.com/X402blockchains/x402-registry/issues/12"
        self.project["approval"]["decisionUrl"] = self.project["approval"]["submissionUrl"] + "#issuecomment-123"
        checker.validate_project(self.project)

    def test_issue_cannot_claim_a_pull_request_review(self):
        self.project["approval"]["submissionUrl"] = "https://github.com/X402blockchains/x402-registry/issues/12"
        self.project["approval"]["decisionUrl"] = self.project["approval"]["submissionUrl"] + "#pullrequestreview-123"
        with self.assertRaisesRegex(ValueError, "issue approval"):
            checker.validate_project(self.project)

    def test_malformed_manifest_is_rejected_cleanly(self):
        invalid = [[], {**self.manifest, "projects": [None]},
                   {**self.manifest, "batches": [None]},
                   {**self.manifest, "batches": [{"batch": 1, "projects": None}]}]
        duplicate = copy.deepcopy(self.manifest)
        duplicate["projects"][1]["name"] = duplicate["projects"][0]["name"].upper()
        invalid.append(duplicate)
        for manifest in invalid:
            with self.subTest(manifest_type=type(manifest).__name__):
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "manifest.json"
                    path.write_text(json.dumps(manifest))
                    with self.assertRaises(ValueError):
                        checker.validate_manifest(path)


if __name__ == "__main__":
    unittest.main()


