"""Shared, offline collections. Only the selected command's data enters the active app."""

import hashlib
import json

from .build import UI_SCRIPTS, WEB, app_template, embed_data, page_parts
from .engines import engine_data


def validate(spec, mode):
    if spec.get("browserApp") or spec.get("media"):
        raise ValueError("Repository, API and media profiles need their own page")
    if spec.get("engine", {}).get("jsCodegen"):
        raise ValueError("Dynamic JavaScript evaluation requires a standalone app")
    if spec.get("engine") and mode == "lite":
        raise ValueError("Mixed toolboxes need --compact or --offline")


def profiles(apps, mode):
    """Build Python runtime and wheel pools once. Preserve the original switcher order."""
    groups = {}
    panels = [None] * len(apps)
    for i, app in enumerate(apps):
        validate(app.spec, mode)
        if app.spec.get("engine"):
            panels[i] = engine_data(app, mode)
        else:
            key = (app.spec["python"], app.spec["fast_start"])
            groups.setdefault(key, []).append(i)
    for indices in groups.values():
        _, _, data = page_parts([apps[i] for i in indices], mode)
        if len(indices) == 1:
            panels[indices[0]] = data
            continue
        for i, item in zip(indices, data.pop("catalog"), strict=True):
            # Discard wheels that only belong to other entries before encoding any references.
            records = [*item["spec"]["packages"], *item["spec"].get("libraries", ())]
            pool = {p["sha256"]: data["pool"][p["sha256"]] for p in records}
            panels[i] = {**data, **item, "pool": pool}
    return panels


class Blocks:
    """Intern identical resources by content. A DOM block is parsed only on selection."""

    def __init__(self):
        self.index = {}
        self.parts = []

    def slot(self, value):
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        key = hashlib.sha256(text.encode("utf8")).digest()
        if key not in self.index:
            idx = len(self.parts)
            self.index[key] = idx
            self.parts.append(
                f'<script id="asset-{idx}" data-asset type="application/json">{text}</script>'
            )
        return self.index[key]

    def entry(self, panel):
        fields = {}
        for key, value in panel.items():
            if key == "spec":
                continue
            if isinstance(value, dict):
                fields[key] = {name: self.slot(item) for name, item in value.items()}
            else:
                fields[key] = self.slot(value)
        spec = panel["spec"]
        return dict(
            spec={"id": spec["id"], "title": spec["title"]},
            slots={"spec": self.slot(spec), **fields},
        )


def render(apps, mode):
    """Reuse the form UI without combining unrelated runtimes or relaxing their policy."""
    blocks = Blocks()
    entries = [blocks.entry(item) for item in profiles(apps, mode)]
    features = ["engine"]
    if any(app.spec.get("fileTool") for app in apps):
        features.append("file-app")
    if any(app.spec.get("workspace") for app in apps):
        features.append("workspace")
    if any(app.spec.get("engine", {}).get("abi") == "xdiff" for app in apps):
        features.append("git")
    modules = {"file-app": "file-preview", "git": "git-preview"}
    scripts = ["toolbox.js", *(modules.get(name, name) + ".js" for name in features)]
    renderer = any(app.spec.get("engine", {}).get("abi") == "dom" for app in apps)
    if renderer:
        scripts.append("document-frame.js")
    css = "\n".join((WEB / (name + ".css")).read_text("utf8") for name in ["style", *features])
    js = "\n".join((WEB / name).read_text("utf8") for name in [*scripts, *UI_SCRIPTS])
    template = app_template("'none'", css, document=renderer)
    template = template.replace(
        "__PROGRAM__", "\n".join(blocks.parts) + f"<script>{js}</script>", 1
    )
    return embed_data(template, {"catalog": entries})
