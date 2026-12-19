import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("render_corpus", ROOT / "tests/render.py")
render_corpus = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(render_corpus)


class TargetedRenderScope(unittest.TestCase):
    def test_applications_bundle_can_be_empty_but_other_charts_stay_required(self):
        empty = {}
        bundle = {"applications": {"enabled": True}}
        with mock.patch.object(render_corpus, "_render_target_case") as render_case:
            render_corpus._render_bundle_target({"name": "applications"}, bundle, "1.36", "bundle-shared", empty)
            self.assertFalse(render_case.call_args.kwargs["required"])
            render_corpus._render_bundle_target({"name": "applications"}, bundle, "1.36", "bundle-workload", empty)
            self.assertFalse(render_case.call_args.kwargs["required"])
            render_corpus._render_bundle_target({"name": "security"}, {"security": {"enabled": True}}, "1.36", "bundle-shared", empty)
            self.assertTrue(render_case.call_args.kwargs["required"])

    def test_full_api_corpus_includes_first_http_example(self):
        expected = [
            {"apiVersion": "apps/v1", "kind": "Deployment"},
            {"apiVersion": "v1", "kind": "Service"},
        ]
        with mock.patch.object(render_corpus, "render", return_value=expected) as render:
            docs = render_corpus.render_first_http_corpus("1.36")
        render.assert_called_once_with(
            "applications",
            render_corpus.read(render_corpus.R / "examples/01-first-application/values.yaml"),
            "1.36",
            "first-http-application-api-corpus",
        )
        self.assertEqual({doc["kind"] for doc in docs}, {"Deployment", "Service"})

    def test_full_api_corpus_rejects_missing_example_resource(self):
        with mock.patch.object(
            render_corpus, "render", return_value=[{"apiVersion": "apps/v1", "kind": "Deployment"}]
        ):
            with self.assertRaisesRegex(AssertionError, "one Deployment and one Service"):
                render_corpus.render_first_http_corpus("1.36")

    def test_root_index_contains_each_platform_apps_line(self):
        roots = render_corpus.chart_root_index()
        platform = [target for target in roots.values() if target["name"] == "platform-apps"]
        self.assertTrue(platform)
        self.assertEqual(len(platform), len({target["line"] for target in platform}))
        self.assertTrue(all(target["path"].endswith("/".join(target["line"].split("/"))) for target in platform))

    def test_targeted_renderer_accepts_exact_indexed_line(self):
        roots = render_corpus.chart_root_index()
        target = next(item for item in roots.values() if item["name"] == "platform-apps")
        self.assertEqual(render_corpus.validate_chart_targets([target]), [target])

    def test_targeted_renderer_rejects_nonmember_and_duplicate_roots(self):
        roots = render_corpus.chart_root_index()
        target = next(item for item in roots.values() if item["name"] == "platform-apps")
        invalid = {**target, "line": "9/9"}
        with self.assertRaisesRegex(ValueError, "unknown or duplicated"):
            render_corpus.validate_chart_targets([invalid])
        with self.assertRaisesRegex(ValueError, "unknown or duplicated"):
            render_corpus.validate_chart_targets([target, target])

    def test_scoped_unvalidated_inventory_contains_only_present_gvks(self):
        with tempfile.TemporaryDirectory() as temporary:
            corpus = pathlib.Path(temporary)
            (corpus / "selected.yaml").write_text(
                "apiVersion: argoproj.io/v1alpha1\nkind: Application\nmetadata: {name: test}\n"
                "---\napiVersion: example.invalid/v1\nkind: Unknown\nmetadata: {name: ignored}\n"
            )
            inventory = render_corpus.targeted_unvalidated_inventory(corpus)
        self.assertEqual(list(inventory), ["argoproj.io/v1alpha1/Application"])
        self.assertEqual(inventory["argoproj.io/v1alpha1/Application"]["reason"], "CRDNotVendoredOrLocked")


if __name__ == "__main__":
    unittest.main()
