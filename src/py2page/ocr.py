"""Shared bindings for the Tesseract CLI and Python's packaged helper.

Only the selected language files go into the page. There is no browser-side
model downloader, language path lookup or fallback to an unrequested language.
"""

import shlex

from .filefields import choice, control, guest_file, literal, take

MODELS_URL = "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@4.1.0/"
MODELS = {
    "amh": "3ec3311833a108e07d58a1152b00c0cf1848752e4f85769d46e8ca2b718a2ccc",
    "ara": "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729",
    "ben": "31163084c279aaebd376216f0c3d5c17ad4b5fee8db49dae79c20000b5de5964",
    "bul": "aebc9b0fcc8cfaf8a9f38a02bb7b85052bd850744696a2c11cf0081820e5b21e",
    "cat": "250db73cd5b380d2798581295dc12f20d0828cdb335a65d833d12dfdbf57117d",
    "ces": "934bcaf97ef3348413263331131c9fa7f55f30db333c711929c124fb635f7e1b",
    "chi_sim": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730",
    "chi_tra": "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b",
    "dan": "acb1fd074487a31d1294fcdfd7d7c673467ffd8aeacb2ccd61ebcbf04eb4e2fa",
    "deu": "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d",
    "ell": "4fba8a0b461038d51f1c20d043d4f2ac38c4e778f1b90830847f7bd8fa3ba726",
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "fas": "db1c0a91208aff00d3cf1ed2c1d23f76419afd5f024688b4f71adc3f2ce4a505",
    "fil": "2b17f68014ab44b88b5e2334ebcd0ce0090d9af7c6fbef6fab22e0bbd9a934dd",
    "fin": "61a04cd62b507c3d9ae0e1cda399e6715ebf49dea9df47897c8acdcd3bd3e13c",
    "fra": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca",
    "heb": "11f9e43ab227f786352a50f75c94c2e9906f1baba86d93276da19da7ce0904db",
    "hin": "4c73ffc59d497c186b19d1e90f5d721d678ea6b2e277b719bee4e2af12271825",
    "hun": "35067e7cfe102dcdc953f9a758fdfaa6296b17a1ee6d874ee780fa306430b9fb",
    "ind": "69786901da87ab8766c1ea7fbb10b28f2110c14da3f6c8f2735df131fba95d88",
    "ita": "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827",
    "jpn": "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d",
    "kor": "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2",
    "mal": "bd05cbf1b197e7810d2903419aedb06f9ef77bfedf50b358673c1d18d707cdb4",
    "nld": "ced0e5e046a84c908a6aa7accbef9a232c4a5d9a8276691b81c6ee64d02963f6",
    "nor": "0451eb4f8049ae78196806bf878a389a2f40f1386fe038568cf4441226ba6ef2",
    "pol": "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2",
    "por": "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb",
    "pus": "f15550bfe3a20ca781cf5afb7b2af6ee769c6521cf4bb990848e72856b484600",
    "ron": "9adfde6b51ba4b97efd10ea37c3070fd3fc2bad7815e81f5c3c198cd96216cc9",
    "rus": "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225",
    "spa": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
    "swe": "f7304988d41f833efebcc2d529df54b1903ecebbc3da1faabd19a0fddd4fe586",
    "tam": "d02fbec24be4b07e32e80d0ccfc3b6b67a3c5d61c9d0a7c8532677990912c6ec",
    "tha": "294227cc2d1292b0acb28d61d4115c88252b96d466ca90b417cf4cf0c67bf07c",
    "tur": "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7",
    "ukr": "d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b",
    "urd": "62e8250ce2a994106e313a82e26a516a39e2cf159d0ce3c5b5008387fd0d555f",
    "vie": "79df64caf7bcfb2a27df5042ecb6121e196eada34da774956995747636d5bfa1",
}
PSM = {
    "3": ("Automatic", "自动分析"),
    "4": ("Single column", "单栏"),
    "5": ("Vertical block", "竖排文本块"),
    "6": ("Single block", "单个文本块"),
    "7": ("Single line", "单行"),
    "8": ("Single word", "单词"),
    "9": ("Word in a circle", "圆内单词"),
    "10": ("Single character", "单个字符"),
    "11": ("Sparse text", "分散文本"),
    "13": ("Raw line", "原始行"),
}
FORMATS = {
    "txt": ("Plain text", "纯文本"),
    "pdf": ("Searchable PDF", "可搜索的 PDF"),
    "tsv": ("Word positions (TSV)", "词语位置 (TSV)"),
    "makebox": ("Character boxes", "字符位置 (BOX)"),
    "hocr": ("Layout (hOCR)", "版面 (hOCR)"),
}


def languages(cfg, examples=()):
    selected = cfg.get("ocr_languages", [])
    if not isinstance(selected, list) or not all(isinstance(n, str) for n in selected):
        raise ValueError("Specify OCR language codes as a list")
    names = list(selected)
    for example in examples:
        parts = shlex.split(example)
        if "-l" not in parts and not selected:
            names.append("eng")
        if "-l" in parts:
            index = parts.index("-l") + 1
            if index < len(parts):
                names.extend(parts[index].split("+"))
    if not names:
        names = ["eng"]
    for name in names:
        if name not in MODELS:
            raise ValueError(f"Unsupported OCR language {name!r}. Choose from {', '.join(MODELS)}")
    if len(set(names)) > 4:
        raise ValueError("Choose up to four OCR languages per app")
    return {name: MODELS[name] for name in names}


def helper_languages(cfg):
    """Only infer familiar language flags when the helper is already requested."""
    if cfg.get("ocr_languages"):
        return languages(cfg)
    items = cfg.get("example") or cfg.get("examples") or []
    names = []
    for item in [items] if isinstance(items, str) else items:
        command = item if isinstance(item, str) else item.get("command", "")
        tokens = shlex.split(command)
        requested = []
        for i, token in enumerate(tokens):
            opt, sep, arg = token.partition("=")
            if opt in ("-l", "--lang", "--language"):
                if not sep and i + 1 < len(tokens):
                    arg = tokens[i + 1]
                codes = arg.split("+")
                if all(code in MODELS for code in codes):
                    requested.extend(codes)
        names.extend(requested or ["eng"])
    return languages({"ocr_languages": names})


def model_assets(models):
    from .packages import fetch

    return {
        "lang_" + code: fetch(MODELS_URL + code + ".traineddata", MODELS[code]) for code in models
    }


def fields(tokens, models, zh, *, demo=False):
    """Bind one input, output base, language combination, segmentation and format."""
    src = take(tokens, "tesseract")
    dest = take(tokens, src)
    if dest not in ("-", "stdout"):
        guest_file(dest)
    options = {}
    while tokens and tokens[0] in ("-l", "--psm"):
        flag = tokens.pop(0)
        if flag in options:
            raise ValueError(f"Repeated Tesseract option {flag}")
        options[flag] = take(tokens, flag)
    fmt = tokens.pop(0) if tokens else "txt"
    if tokens or fmt not in FORMATS:
        raise ValueError(
            "Use tesseract picture.png result [-l eng] [--psm 3] [txt|pdf|tsv|makebox|hocr]"
        )
    lang = options.get("-l", "+".join(models) if demo or "eng" not in models else "eng")
    if not set(lang.split("+")).issubset(models) or len(lang.split("+")) > 4:
        raise ValueError("Declare the requested OCR languages or add -l LANG to each example")
    choices = list(dict.fromkeys([lang, "+".join(models), *models]))
    names = {
        "eng": ("English", "英语"),
        "chi_sim": ("Chinese (simplified)", "简体中文"),
        "chi_tra": ("Chinese (traditional)", "繁体中文"),
        "fra": ("French", "法语"),
        "deu": ("German", "德语"),
        "spa": ("Spanish", "西班牙语"),
        "jpn": ("Japanese", "日语"),
        "kor": ("Korean", "韩语"),
        "amh": ("Amharic", "阿姆哈拉语"),
        "ara": ("Arabic", "阿拉伯语"),
        "ben": ("Bengali", "孟加拉语"),
        "bul": ("Bulgarian", "保加利亚语"),
        "cat": ("Catalan", "加泰罗尼亚语"),
        "ces": ("Czech", "捷克语"),
        "dan": ("Danish", "丹麦语"),
        "ell": ("Greek", "希腊语"),
        "fas": ("Persian", "波斯语"),
        "fil": ("Filipino", "菲律宾语"),
        "fin": ("Finnish", "芬兰语"),
        "heb": ("Hebrew", "希伯来语"),
        "hin": ("Hindi", "印地语"),
        "hun": ("Hungarian", "匈牙利语"),
        "ind": ("Indonesian", "印尼语"),
        "ita": ("Italian", "意大利语"),
        "mal": ("Malayalam", "马拉雅拉姆语"),
        "nld": ("Dutch", "荷兰语"),
        "nor": ("Norwegian", "挪威语"),
        "pol": ("Polish", "波兰语"),
        "por": ("Portuguese", "葡萄牙语"),
        "pus": ("Pashto", "普什图语"),
        "ron": ("Romanian", "罗马尼亚语"),
        "rus": ("Russian", "俄语"),
        "swe": ("Swedish", "瑞典语"),
        "tam": ("Tamil", "泰米尔语"),
        "tha": ("Thai", "泰语"),
        "tur": ("Turkish", "土耳其语"),
        "ukr": ("Ukrainian", "乌克兰语"),
        "urd": ("Urdu", "乌尔都语"),
        "vie": ("Vietnamese", "越南语"),
    }
    language = choice("-l", "识别语言" if zh else "Language", lang, choices)
    language.update(
        optionLabels={
            k: " + ".join(names.get(code, (code, code))[zh] for code in k.split("+"))
            for k in choices
        }
    )
    mode = choice("--psm", "文字布局" if zh else "Page layout", options.get("--psm", "3"), PSM)
    mode.update(optionLabels={k: v[zh] for k, v in PSM.items()})
    out = control(
        "format",
        "输出格式" if zh else "Output format",
        fmt,
        "select",
        choices=list(FORMATS),
        optionLabels={k: v[zh] for k, v in FORMATS.items()},
    )
    return (
        src,
        ("output" if dest in ("-", "stdout") else dest)
        + "."
        + ("box" if fmt == "makebox" else fmt),
        [dict(kind="file", key="source", value=src), literal(dest), language, mode, out],
    )
