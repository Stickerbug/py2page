"""Static contracts for single-site clients and example conversion."""

import json
import unittest
from unittest.mock import patch

from py2page.browserapps import git_extension, origin
from py2page.build import render_apps
from py2page.cli import parser, plan
from py2page.engines import prepare_tool


def prepare(tool, **options):
    return prepare_tool(dict(tool=tool, **options), "compact")


class Clients(unittest.TestCase):
    def test_inference(self):
        def check(*examples):
            return plan(
                parser().parse_args(["check", *[a for ex in examples for a in ("-e", ex)]])
            )[2]

        spec = check(
            "git init -b develop", "git add .", "git commit -m 'Ship changes'", "git log --oneline"
        )
        self.assertEqual(spec["preset"], {"branch": "develop", "message": "Ship changes"})
        self.assertFalse(spec["demo"])
        self.assertEqual(check("git diff --no-index a b")["engine"]["abi"], "xdiff")
        spec = check(
            "git clone https://github.com/octocat/Hello-World.git", "git pull origin master"
        )
        self.assertEqual(spec["origin"], "https://github.com")
        self.assertEqual(spec["preset"], {"repo": "octocat/Hello-World", "remoteBranch": "master"})
        spec = check("gh issue list -R local/project --limit 12", "gh pr list -R local/project")
        self.assertEqual(spec["origin"], "https://api.github.com")
        self.assertEqual(spec["tasks"][0]["fields"][-1]["value"], "12")

    def test_github_workspace(self):
        spec = plan(
            parser().parse_args(
                ["check", "-e", "gh repo clone octocat/Spoon-Knife -- --branch preview/docs"]
            )
        )[2]
        self.assertEqual(spec["name"], "github")
        self.assertEqual(spec["origin"], "https://api.github.com")
        self.assertEqual(
            spec["preset"], {"repo": "octocat/Spoon-Knife", "remoteBranch": "preview/docs"}
        )
        app = prepare(
            "github",
            example=[
                "git clone https://github.com/local/example.git",
                "git pull origin main",
                "git commit -m 'Improve docs'",
            ],
        )
        self.assertEqual(
            app.spec["preset"],
            {"repo": "local/example", "remoteBranch": "main", "message": "Improve docs"},
        )
        page = render_apps([app], "compact")
        self.assertIn("connect-src https://api.github.com", page)
        self.assertNotIn("chrome.permissions.request", page)
        self.assertNotIn("extension", app.spec)
        self.assertEqual(prepare("gh").spec["browserApp"], "api")
        self.assertNotIn("github", prepare("git-repo").spec)
        for options in [
            {"example": "gh repo clone ../outside"},
            {"example": ["gh repo clone one/repo", "gh repo clone two/repo"]},
            {"example": "gh repo clone user/repo -- --branch ../bad"},
            {"example": "git clone https://git.example.org/a/b.git"},
            {"api_base": "https://token@host.invalid"},
            {"git_extension": True},
            {"example": "git push --force"},
        ]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                prepare("github", **options)

    def test_inert_and_offline(self):
        page = render_apps(
            [prepare("git-repo", title="</script><script>bad()</script>")], "compact"
        )
        self.assertNotIn("<script>bad()", page)
        self.assertIn("connect-src 'none'", page)
        self.assertNotIn("api.github.com", page)
        with patch("py2page.browserapps.LIBRARIES", {"buffer-6.0.3.js": "x"}):
            with self.assertRaisesRegex(ValueError, "Checksum"):
                render_apps([prepare("git-repo")], "compact")

    def test_no_raw_host_or_token_in_examples(self):
        for value in [
            "http://remote.invalid",
            "https://owner@host.invalid",
            "https://example.org/dir",
            "https://example.invalid?token=x",
            "https://*.example.org",
            "file:///tmp",
            "https://host:99999",
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                origin(value)
        for command in [
            "gh api https://other.invalid/",
            "gh api test -f token=secret",
            "gh api test -f from=@private",
            "gh api ../test",
            "gh api test -X DELETE",
            "gh issue list -R a/../../b",
            "gh auth token",
            "gh issue list --limit 101",
            "gh pr merge 5 --rebase --merge",
            "git push --force",
            "git clone https://token@host.invalid/u/p.git",
        ]:
            with self.subTest(command=command), self.assertRaises(ValueError):
                prepare(command.split()[0], example=command)

    def test_optional_extension(self):
        app = prepare("git-repo", git_extension=True)
        files = git_extension(app)
        manifest = json.loads(files["manifest.json"])
        self.assertEqual(manifest["optional_host_permissions"], ["https://github.com/*"])
        self.assertNotIn("host_permissions", manifest)
        self.assertNotIn("content_scripts", manifest)
        self.assertIn('src="app.js"', files["index.html"])
        self.assertNotIn("unsafe-eval", manifest["content_security_policy"]["extension_pages"])
        self.assertNotIn("eval(", files["worker.js"])

    def test_custom_routes(self):
        field = {"key": "item", "label": "Product"}
        path = "stock/{item}"
        app = prepare(
            "api",
            api_base="https://example.invalid",
            requests=[{"title": "Stock", "path": path, "fields": [field]}],
        )
        self.assertEqual(app.spec["tasks"][0]["fields"][0]["location"], "path")
        for request in (
            {"path": path},
            {"path": "foo", "fields": [field, field]},
            {"path": "//example.invalid"},
            {"path": "foo", "headers": {"Authorization": "bad"}},
        ):
            with self.subTest(request=request), self.assertRaises(ValueError):
                prepare(
                    "api",
                    api_base="https://example.invalid",
                    requests=[dict(request, title="Example")],
                )
