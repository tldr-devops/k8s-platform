import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_doc_links", ROOT / "scripts/check-doc-links.py")
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


class DocumentationLinks(unittest.TestCase):
    def test_heading_anchor_slug_and_duplicates(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "doc.md"
            path.write_text("# Hello, World!\n# Hello, World!\n", encoding="utf-8")
            self.assertEqual(checker.anchors(path), {"hello-world", "hello-world-1"})

    def test_local_links_and_external_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            (root / "guide.md").write_text("# Start\n", encoding="utf-8")
            source = root / "README.md"
            source.write_text("[ok](guide.md#start) [web](https://example.invalid/a)\n", encoding="utf-8")
            original = checker.ROOT
            checker.ROOT = root
            try:
                self.assertEqual(checker.check([source]), [])
            finally:
                checker.ROOT = original

    def test_link_like_syntax_in_inline_code_is_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            source = root / "README.md"
            source.write_text('Example: `[helper](corpus)` and ``[also](missing)``.\n[real](missing.md)\n', encoding="utf-8")
            original = checker.ROOT
            checker.ROOT = root
            try:
                errors = checker.check([source])
            finally:
                checker.ROOT = original
            self.assertEqual(len(errors), 1)
            self.assertIn("missing.md", errors[0])

    def test_missing_file_anchor_and_escape_report_errors(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            source = root / "README.md"
            source.write_text("[file](missing.md) [anchor](README.md#absent) [escape](../outside.md)\n", encoding="utf-8")
            original = checker.ROOT
            checker.ROOT = root
            try:
                errors = checker.check([source])
            finally:
                checker.ROOT = original
            self.assertEqual(len(errors), 3)
            self.assertTrue(any("missing file" in error for error in errors))
            self.assertTrue(any("missing anchor" in error for error in errors))
            self.assertTrue(any("escapes repository" in error for error in errors))

    def test_existing_directory_is_valid_without_fragment_but_not_with_one(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            (root / "guide").mkdir()
            source = root / "README.md"
            source.write_text("[directory](guide/) [bad](guide/#anchor)\n", encoding="utf-8")
            original = checker.ROOT
            checker.ROOT = root
            try:
                errors = checker.check([source])
            finally:
                checker.ROOT = original
            self.assertEqual(len(errors), 1)
            self.assertIn("missing anchor", errors[0])

    def test_text_file_line_fragments_must_reference_existing_lines(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            (root / "script.py").write_text("one\ntwo\n", encoding="utf-8")
            source = root / "README.md"
            source.write_text("[valid](script.py#L1-L2) [invalid](script.py#L3)\n", encoding="utf-8")
            original = checker.ROOT
            checker.ROOT = root
            try:
                errors = checker.check([source])
            finally:
                checker.ROOT = original
            self.assertEqual(len(errors), 1)
            self.assertIn("L3", errors[0])


if __name__ == "__main__":
    unittest.main()
