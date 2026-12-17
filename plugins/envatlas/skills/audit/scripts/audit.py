"""Read-only, name-only environment-variable documentation audit."""
import argparse
import ast
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import stat
import subprocess

KEY = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z", re.ASCII)
DECL = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=", re.ASCII)
EXAMPLES = (".env.example", ".env.sample", ".env.template")
SOURCE = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
EXCLUDED = {"node_modules", "vendor", "dist", "build", ".venv", "venv", "__pycache__", ".git"}
FILE_LIMIT = 512 * 1024
PROJECT_LIMIT = 32 * 1024 * 1024
FILE_COUNT = 10000
JS_TOKEN = re.compile(
    r"(?P<ignore>\s+|//[^\n]*|/\*[\s\S]*?(?:\*/|$))"
    r"|(?P<literal>\"(?:\\[\s\S]|[^\"\\\n])*\"|'(?:\\[\s\S]|[^'\\\n])*')"
    r"|(?P<template>`(?:\\[\s\S]|[^`\\])*(?:`|$))"
    r"|(?P<word>[a-zA-Z_$][a-zA-Z0-9_$]*)|(?P<other>[\s\S])"
)
REGEX_TAIL = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[a-zA-Z]*")


def py_scan(text):
    tree = ast.parse(text)
    os_alias, get_alias, env_alias = set(), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            os_alias.update(a.asname or a.name for a in node.names if a.name == "os")
        elif isinstance(node, ast.ImportFrom) and node.module == "os" and not node.level:
            get_alias.update(a.asname or a.name for a in node.names if a.name == "getenv")
            env_alias.update(a.asname or a.name for a in node.names if a.name == "environ")

    def name(x, allowed):
        return isinstance(x, ast.Name) and x.id in allowed

    def os_member(x, member):
        return isinstance(x, ast.Attribute) and x.attr == member and name(x.value, os_alias)

    def environ(x):
        return name(x, env_alias) or os_member(x, "environ")

    locations, dynamic = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (os_member(node.func, "getenv") or name(node.func, get_alias)
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "get" and environ(node.func.value))):
            item = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "key"), None)
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and environ(node.value):
            item = node.slice
        else:
            continue
        if isinstance(item, ast.Constant) and isinstance(item.value, str) and KEY.fullmatch(item.value):
            locations.append((item.value, node.lineno))
        else:
            dynamic.append(node.lineno)
    return locations, dynamic


def js_tokens(text):
    pos, line, prior = 0, 1, ""
    while pos < len(text):
        match = JS_TOKEN.match(text, pos)
        value, kind = match.group(), match.lastgroup
        if value == "/" and prior in ("", "=", "(", "[", ":", "!", ",", ";", "return", "=>"):
            regex = REGEX_TAIL.match(text, pos)
            if regex:
                value, kind = regex.group(), "regex"
        if kind != "ignore":
            yield value, line, kind
            prior = value
        line += value.count("\n")
        pos += len(value)


def js_scan(text):
    tokens = list(js_tokens(text))
    hits, dynamic = [], []
    for i, (value, line, kind) in enumerate(tokens):
        if kind != "word" or value != "process" or (i and tokens[i-1][0] in (".", "#")):
            continue
        seq = tokens[i:i+7]
        if [x[0] for x in seq[:3]] != ["process", ".", "env"]:
            continue
        if len(seq) >= 5 and seq[3][0] == "." and KEY.fullmatch(seq[4][0]):
            hits.append((seq[4][0],line))
        elif (len(seq) >= 6 and seq[3][0] == "[" and seq[5][0] == "]" and
                seq[4][2] == "literal" and KEY.fullmatch(seq[4][0][1:-1])):
            hits.append((seq[4][0][1:-1],line))
        else:
            dynamic.append(line)
    return hits, dynamic


def git_names(root):
    args = ["git", "-C", str(root), "ls-files", "--cached", "--full-name", "-z"]
    env = {k:os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    prefix = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-prefix"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=10)
    if prefix.returncode or prefix.stdout.strip():
        raise ValueError("Pass the root of a Git working tree")
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as proc:
        raw=proc.stdout.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:
            proc.kill()
            raise ValueError("Tracked path list exceeds 4 MiB")
        if proc.wait(timeout=15):
            raise ValueError("Pass the root of a Git working tree")
    return sorted(set(os.fsdecode(p) for p in raw.split(b"\0") if p))


def read_regular(root, name):
    path=Path(name)
    if path.is_absolute() or ".." in path.parts or not name.isprintable():
        raise ValueError("Unsupported path")
    current=root
    for part in path.parts:
        current=current/part
        if current.is_symlink():
            raise ValueError("Symlink skipped")
    if not stat.S_ISREG(current.stat().st_mode):
        raise ValueError("Not a regular file")
    with current.open("rb") as handle:
        raw=handle.read(FILE_LIMIT+1)
    if len(raw)>FILE_LIMIT:
        raise ValueError("File exceeds 512 KiB")
    return raw.decode("utf-8-sig"),len(raw)


def example_keys(text):
    """Collect names only; lines inside quoted values are not declarations."""
    keys = set()
    quote = None
    for line in text.splitlines():
        if quote is None:
            match = DECL.match(line)
            if not match:
                continue
            keys.add(match[1])
            value = line[match.end():].lstrip()
            if not value or value[0] not in ("'", '"'):
                continue
            quote, line = value[0], value[1:]
        chars = iter(line)
        for char in chars:
            if char == '\\':
                next(chars, None)
            elif char == quote:
                quote = None
                break
    return keys


def audit(root, supplied):
    root=root.resolve()
    tracked=git_names(root)
    if len(tracked)>FILE_COUNT:
        raise ValueError("Tracked path limit exceeded; audit a smaller checkout")
    if supplied is None:
        example=next((name for name in EXAMPLES if name in tracked),None)
    else:
        example=Path(supplied).as_posix()
        if Path(example).name not in EXAMPLES or example not in tracked:
            raise ValueError("Example must be a tracked .env.example, .env.sample, or .env.template")
    keys=set()
    if example:
        contents,_=read_regular(root,example)
        keys=example_keys(contents)
    uses, dynamic, skipped=defaultdict(set), set(), []
    budget=0
    for name in tracked:
        path=Path(name)
        if (path.suffix.lower() not in SOURCE or path.name.startswith(".env") or
                any(part in EXCLUDED for part in path.parts[:-1])):
            continue
        try:
            content,size=read_regular(root,name)
            budget+=size
            if budget>PROJECT_LIMIT:
                break
            hits, uncertain=(py_scan if path.suffix.lower()==".py" else js_scan)(content)
            for key,line in hits:
                uses[key].add((name,line))
            dynamic.update((name,line) for line in uncertain)
        except (UnicodeError, OSError, ValueError, SyntaxError, RecursionError):
            if name.isprintable():
                skipped.append(name)
    found=set(uses)
    def locations(values):
        return [{"path":path,"line":line} for path,line in sorted(values)]
    return {"example":example,"missing_from_example":sorted(found-keys),
            "documented_and_detected":sorted(found&keys),"example_only":sorted(keys-found),
            "references":{key:locations(uses[key]) for key in sorted(uses)},
            "dynamic_locations":locations(dynamic),"skipped_files":skipped,
            "source_budget_reached":budget>PROJECT_LIMIT}


def safely_display(path):
    raw = json.dumps(path)
    return "".join(c if c.isalnum() or c in ' ._/-"' else f"&#{ord(c)};" for c in raw)


def md(report):
    lines=["# EnvAtlas configuration audit","",
           "Example: "+(safely_display(report["example"]) if report["example"] else "none tracked"),""]
    for title,key in (("Missing from example","missing_from_example"),
                      ("Documented and detected","documented_and_detected"),
                      ("Example only (not necessarily unused)","example_only")):
        lines.extend([f"## {title}", ""])
        for item in report[key]:
            refs=report["references"].get(item,[])
            lines.append(f"- {item}" + (": "+", ".join(safely_display(r["path"])+f":{r['line']}" for r in refs) if refs else ""))
        if not report[key]:
            lines.append("_None._")
        lines.append("")
    lines.extend([f"Dynamic or unsupported locations: {len(report['dynamic_locations'])}.",
                  f"Skipped files: {len(report['skipped_files'])}.",
                  f"Source limit reached: {'yes' if report['source_budget_reached'] else 'no'}.",
                  "", "Static names only. Presence does not prove a variable is required."])
    return "\n".join(lines)+"\n"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo",type=Path)
    p.add_argument("--example")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    try:
        report=audit(args.repo,args.example)
        if args.out:
            args.out.mkdir()
            (args.out/"audit.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
            (args.out/"audit.md").write_text(md(report),encoding="utf-8")
            (args.out/"missing.env.example").write_text("".join(k+"=\n" for k in report["missing_from_example"]),encoding="utf-8")
        else:
            print(md(report),end="")
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        p.exit(2,f"EnvAtlas could not complete the audit ({type(exc).__name__}). Check the checkout and example path.\n")


if __name__=="__main__":
    main()
