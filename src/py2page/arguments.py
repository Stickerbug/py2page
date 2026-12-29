"""Bind an example to known options without a shell or help subprocess."""

from .analyze import is_option


def bind(argv, options):
    aliases = {s: o for o in options for s in o["aliases"]}
    # Avoid interpreting -crf as -c rf in a single-dash long-option dialect.
    short = not any(len(a) > 2 and not a.startswith("--") for a in aliases)
    parts = []
    i = 0
    parsing = True
    while i < len(argv):
        token = argv[i]
        i += 1
        if parsing and token == "--":
            parsing = False
            parts.append(dict(literal="--"))
            continue
        if not parsing or not is_option(token, aliases):
            parts.append(dict(value=token))
            continue
        flag, eq, tail = token.partition("=")
        join = "=" if eq else None
        if flag not in aliases and ":" in token:
            base, _, value = token.partition(":")
            if aliases.get(base, {}).get("join") == ":":
                flag, join, tail = base, ":", value
        cluster = None
        if short and flag not in aliases and len(token) > 2 and not token.startswith("--"):
            # A POSIX cluster may end with a value-taking flag (-czf out.tar.gz).
            for j, ch in enumerate(token[1:], 1):
                opt = aliases.get("-" + ch)
                if not opt:
                    raise ValueError(f"Unsupported short flag -{ch} in {token}")
                if opt["arity"]:
                    flag = "-" + ch
                    tail = token[j + 1 :]
                    join = "" if tail else None
                    break
                cluster = i
                parts.append(
                    dict(flag=opt["flag"], spelling="-" + ch, values=[], join=None, cluster=i)
                )
            else:
                continue
        option = aliases.get(flag)
        if option is None and ":" in flag:
            base = aliases.get(flag.split(":", 1)[0])
            if base and base.get("specifier"):
                option = base
        if not option:
            raise ValueError(f"Unsupported option {flag} in this command scope")
        count = option["arity"]
        if (
            option.get("booleanOperand")
            and join is None
            and i < len(argv)
            and argv[i] in ("true", "false")
        ):
            count = 1
        if join is not None and not count:
            raise ValueError(f"{flag} does not take a value")
        if option.get("optional") and join is None:
            # Commander consumes a separated optional operand if the next
            # token is not an option. A GNU help signature alone implies no
            # such rule, so keep its attached-only behavior.
            if not option.get("optionalOperand") or i == len(argv) or is_option(argv[i], aliases):
                count = 0
        values = [] if join is None else [tail]
        rest = count - len(values)
        if i + rest > len(argv):
            raise ValueError(f"{flag} expects {count} value(s)")
        values.extend(argv[i : i + rest])
        i += rest
        part = dict(flag=option["flag"], spelling=flag, values=values, join=join)
        if cluster:
            part["cluster"] = cluster
        if option.get("sensitive"):
            part.update(values=[""] * count, redacted=True)
        parts.append(part)
    return parts


def label_tasks(tasks):
    """Name tabs by a distinguishing option. Never put free-form input on a tab."""
    from collections import Counter

    from .analyze import title

    if len(tasks) < 2:
        return
    labels = []
    for task in tasks:
        candidates = []
        for field in task.get("parts", task.get("fields", [])):
            if field.get("advanced") or field.get("redacted") or field.get("fixed"):
                continue
            if field.get("key") == "command":
                candidates.append(title(field["value"]))
            if field.get("flag"):
                if field.get("kind") == "select" and field.get("value"):
                    candidates.append(field["value"])
                label = field.get("label") or title(field["flag"])
                candidates.append(label)
                if field.get("kind") == "number" and field.get("value") is not None:
                    candidates.append(f"{label} · {field['value']}")
        labels.append([x for x in candidates if 1 < len(x) <= 24])
    counts = Counter(x for row in labels for x in set(row))
    for task, candidates in zip(tasks, labels):
        task["title"] = next((x for x in candidates if counts[x] == 1), task["title"])
