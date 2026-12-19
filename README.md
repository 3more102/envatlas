# EnvAtlas

**Your code needs it. Does your `.env.example` say so?**

EnvAtlas is a Claude Code plugin that compares static Python, JavaScript,
and TypeScript environment-variable references with a tracked dotenv
example. It reports missing names with file and line numbers, flags
dynamic readers for review, and can generate empty placeholders. It never
runs the project, reads live dotenv files, or includes example values
in its output.

[Download EnvAtlas v0.1.0 ZIP](https://raw.githubusercontent.com/3more102/envatlas/main/downloads/EnvAtlas_Claude_Code_v0.1.0.zip)

## Install in Claude Code

Inside Claude Code:

```text
/plugin marketplace add 3more102/envatlas
/plugin install envatlas@envatlas-marketplace
```

From your project's Git root, use `/envatlas:audit`. Git and Python 3.10+
must be available. To try the plugin directly from a clone instead, start
Claude Code with `claude --plugin-dir /path/to/envatlas/plugins/envatlas`.

See the [Claude Code plugin guide](https://code.claude.com/docs/en/plugins/create)
for plugin loading and validation.

## Demo

[View the example report](demo/example-output/audit.md). Two names are
missing from the example, one is documented, one appears only in the example,
and one dynamic lookup needs review. The bundled example is synthetic.

```sh
python3 demo/replay.py new-report
```

## Read-only CLI

```sh
python3 plugins/envatlas/skills/audit/scripts/audit.py /path/to/repo --out env-audit
```

The output directory must not exist. The command writes JSON, Markdown,
and `missing.env.example`; it does not edit project files. With no
`--out`, it prints Markdown. Supply `--example service/.env.example` to
select another tracked sample. By default it picks the first tracked root
file among `.env.example`, `.env.sample`, and `.env.template`.

## Scope

Reads tracked source paths from the working tree, so local edits to
tracked files are reflected. Ignores untracked files, credential dotenv
files, common generated directories, and symlinks. Python recognizes
ordinary `os.getenv`, `os.environ.get`, and `os.environ[...]` with static
keys and standard import aliases. JS/TS token scanning recognizes direct
`process.env.NAME` and quoted bracket access. Plain assignments to those
locations do not count as reads; comparisons and compound assignments do.
Aliases, optional chaining,
template interpolation, and framework-specific APIs aren't resolved.
Python alias analysis does not resolve shadowing. A missing example name
is not proof it is required, and an example-only name is not proof it is
unused. Reports contain variable names and paths; review before sharing.

```sh
python3 -m unittest discover -s tests -v
claude plugin validate plugins/envatlas
```
