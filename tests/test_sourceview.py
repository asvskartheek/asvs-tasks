from pathlib import Path
import tempfile
import unittest

from console.sourceview import sources, validate_source, MAX_BYTES


class SourceView(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name).resolve() / "code.py"
        self.file.write_bytes(b"# Hello\r\n\nprint('hello')\n")
        self.spec = {"sources": {"example.py": str(self.file)}}
        self.source = sources(self.spec)[0]
        self.anchor = dict(
            kind="code", name="example.py", hash=self.source["hash"], start=1, end=3
        )

    def test_visible_snapshot_and_verified_range(self):
        self.assertEqual(self.source["lines"], ["# Hello", "", "print('hello')"])
        context = validate_source(self.spec, self.anchor)
        self.assertIn("example.py L1-L3", context)
        self.assertNotIn(str(self.file), context)
        self.assertNotIn("hello", context)
        self.assertEqual(set(self.source), {"name", "hash", "lines"})
        self.assertIn(" L1 ", validate_source(self.spec, dict(self.anchor, end=1)))

    def test_reject_invalid_or_stale_anchors(self):
        for change in [
            dict(name="../code.py"),
            dict(name=str(self.file)),
            dict(hash="bad"),
            dict(start=0),
            dict(start=True),
            dict(end=0),
            dict(end=4),
            dict(start=3, end=2),
            dict(end=2.5),
            dict(kind="ui"),
            dict(path="secret"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_source(self.spec, dict(self.anchor, **change))
        self.file.write_text("# Updated\n\nprint('hello')\n")
        with self.assertRaises(ValueError):
            validate_source(self.spec, self.anchor)

    def test_exclude_unsafe_files(self):
        self.assertEqual(sources({}), [])
        self.assertEqual(
            sources({"sources": {str(i): str(self.file) for i in range(5)}}), []
        )
        self.assertEqual(sources({"sources": {"bad/name": str(self.file)}}), [])
        for raw in (b"\0", b"\xff", b"x" * (MAX_BYTES + 1), b"\n" * 4097, b""):
            self.file.write_bytes(raw)
            self.assertEqual(sources(self.spec), [])
        target = self.file.with_name(".env")
        target.write_text("secret")
        self.file.unlink()
        self.file.symlink_to(target)
        for path in (self.file, target, "relative.py"):
            self.assertEqual(sources({"sources": {"safe.py": str(path)}}), [])
