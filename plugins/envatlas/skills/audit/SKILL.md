---
name: audit
description: >-
  Audit statically referenced environment-variable names against a tracked
  .env.example, .env.sample, or .env.template. Use for configuration
  onboarding gaps in Python, JavaScript, or TypeScript projects.
disable-model-invocation: true
---

# EnvAtlas audit

Run the bundled name-only auditor on the user's Git checkout:

```sh
python3 "${CLAUDE_SKILL_DIR}/scripts/audit.py" . [--example path/to/.env.example]
```

Omit the optional flag unless the project has a specific tracked example to compare. Run from the checkout root or pass its path explicitly. Do not read live dotenv files, print values, inspect the runtime process environment, or execute the project. The report compares names to the chosen sample, not every form of documentation.

Lead with names missing from the example and their source locations. Distinguish example-only declarations from unused variables; unsupported readers, additional services and dynamically generated names can make a declaration look unused. A missing example name is not proof that the program requires it to start. Note dynamic readers and skipped source separately.

If asked to save a report, rerun with `--out NEW_DIRECTORY`. The generated `missing.env.example` contains empty placeholders only. Don't edit an existing example file unless asked. Review names and source paths before sharing a report.
