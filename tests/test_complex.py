"""Small offline checks for order, constraints and implicit engine selection."""

import json
import unittest

from py2page.cli import parser, plan


def page(*examples):
    args = parser().parse_args(["check", *[arg for ex in examples for arg in ("-e", ex)]])
    return plan(args)[2]


def fields(spec):
    return {f["key"]: f for f in spec["fields"]}


class ComplexCommands(unittest.TestCase):
    def test_git_selection_and_independent_slots(self):
        spec = page(
            "git diff --no-index --unified=2 --ignore-space-change --histogram a.txt b.txt",
            "git merge-file --stdout --union a.txt base.txt b.txt",
        )
        self.assertEqual(spec["engine"]["abi"], "xdiff")
        self.assertEqual(spec["samples"], [])
        diff, merge = spec["tasks"]
        self.assertEqual(
            [sum(f["kind"] == "file" for f in t["fields"]) for t in (diff, merge)], [2, 3]
        )
        options = fields(diff)
        self.assertEqual(options["-U"]["flag"], "--unified")
        self.assertTrue(options["-U"]["join"])
        self.assertEqual(options["space"]["tokens"]["change"], "--ignore-space-change")
        self.assertEqual(options["--diff-algorithm"]["value"], "histogram")
        self.assertEqual(fields(merge)["favor"]["value"], "union")
        self.assertEqual(fields(merge)["style"]["when"], {"favor": "manual"})
        self.assertEqual(options["input1"]["share"], fields(merge)["input2"]["share"])
        self.assertNotIn("sourceZip", json.dumps(spec))

    def test_distinguish_actions_and_hide_inactive_fields(self):
        spec = page(
            "ffmpeg -ss 2 -i a.mp4 -t 3 -vf scale=360:-2,fps=12 -c:v libx264 -crf 22 -c:a aac -b:a 96k a1.mp4",
            "ffmpeg -i a.mp4 -an -c:v copy a2.mp4",
        )
        self.assertEqual([t["title"] for t in spec["tasks"]], ["Filter video", "Mute video"])
        f = fields(spec)
        self.assertTrue(f["-vf.fps"]["appendValue"])
        self.assertNotIn("copy", f["-vf"]["when"]["-c:v"])
        self.assertEqual(f["-b:a"]["when"]["-an"], False)
        self.assertTrue(f["-b:a"]["advanced"])
        self.assertEqual([row["key"] for row in spec["fields"][:3]], ["-ss", "source", "-t"])

    def test_only_link_matching_cover_geometry(self):
        for resize, expected in (("300x150^", True), ("300x150", False), ("150x300^", False)):
            with self.subTest(resize=resize):
                f = fields(
                    page(f"magick a.png -resize {resize} -gravity center -extent 300x150 b.png")
                )
                self.assertEqual("custom-canvas" in f, expected)
                self.assertEqual(f["-extent"].get("follow"), "-resize" if expected else None)
                self.assertTrue(f["-extent.height"]["appendValue"])

    def test_pandoc_editable_and_fixed_options(self):
        spec = page("pandoc --from=markdown -s --toc -N --toc-depth 3 a.md -o b.html")
        f = fields(spec)
        self.assertEqual(f["--toc-depth"]["when"], {"--toc": True, "--standalone": True})
        self.assertEqual(f["--number-sections"]["flag"], "-N")
        self.assertEqual(
            spec["entry"]["document"], {"from": "markdown", "to": "html", "output-file": "b.html"}
        )
        self.assertEqual(spec["fields"][0]["value"], "--from=markdown")
        self.assertEqual(spec["fields"][-1]["value"], "b.html")

    def test_reject_conflicts_and_unknown_syntax(self):
        for example in (
            "git diff a.txt b.txt",
            "git diff --no-index -w -b a.txt b.txt",
            "git diff --no-index -U0 ../a b",
            "git merge-file -p --ours --theirs a b c",
            "git merge-file --marker-size=0 a b c",
            "git log --graph",
            "ffmpeg -i a.mp4 -t 3 -to 5 out.mp4",
            "ffmpeg -i a.mp4 -vf fps=10 -c:v copy out.mp4",
            "ffmpeg -i a.mp4 -vf scale=360:-2,movie=more.mp4 out.mp4",
            "ffmpeg -i a.mp4 -c copy -af volume=1 out.mp4",
            "magick a.png -extent 33000x400 out.png",
            "pandoc a.md --toc -o b.html",
            "pandoc a.md --columns=40 --wrap=none -o b.txt",
        ):
            with self.subTest(example=example), self.assertRaises(ValueError):
                page(example)
        with self.assertRaisesRegex(ValueError, "one tool"):
            page("ffmpeg -i a.mp4 a.wav", "magick a.png b.jpg")
