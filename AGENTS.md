# AGENTS Guide

This file explains how an agent should work in this repository and gives a quick structure overview.

## Purpose

This project turns Apple security release information into concise internal email notifications for colleagues.

The repository currently supports three core steps:

1. extract release entries from copied Apple release text
2. normalize and enrich the data in JSON
3. render a plain-text email draft or an `.eml` draft

## Repository structure

- `README.md` - main user-facing workflow and operating model
- `AGENTS.md` - agent instructions and repository overview
- `scripts/generate_email_draft.py` - command line tool for extraction, text rendering, and `.eml` rendering
- `scripts/generate_email_draft.py` - command line tool for extraction, text rendering, `.eml` rendering, and deadline `.ics` generation
- `scripts/install_launchd_agent.sh` - installs a LaunchAgent using the current local repo path
- `templates/apple-security-announcement-email.txt` - baseline plain-text notification shape
- `launchd/com.qbic.apple-security-announcements.plist.template` - LaunchAgent template with repo path placeholders
- `examples/announcement-automation-config.sample.json` - sample automation defaults for scheduled fetches
- `examples/apple-security-releases.sample.txt` - sample Apple release text used as extractor input
- `examples/apple-security-announcement.sample.json` - sample normalized data used for rendering
- `scripts/__pycache__/` - Python bytecode cache; not source material

## Working model for agents

When making changes, keep the workflow simple and reviewable:

- Apple source text is the external source of truth for released fixes
- internal inventory or MDM data is the source of truth for affected versions
- JSON is the reviewable handoff format between extraction and notification
- generated mail output should stay deterministic and concise
- generated mail output must stay plain-text UTF-8 only; no rich text and no HTML

## Main commands

Extract structured data from copied Apple release text:

```bash
python3 scripts/generate_email_draft.py extract examples/apple-security-releases.sample.txt
```

Render a plain-text draft:

```bash
python3 scripts/generate_email_draft.py render examples/apple-security-announcement.sample.json
```

Render an `.eml` draft:

```bash
python3 scripts/generate_email_draft.py render-eml examples/apple-security-announcement.sample.json -o draft.eml
```

Render a deadline calendar entry:

```bash
python3 scripts/generate_email_draft.py render-ics examples/apple-security-announcement.sample.json -o apple-security-deadline.ics
```

Fetch Apple's current release page and prepare normalized JSON:

```bash
python3 scripts/generate_email_draft.py prepare-latest examples/announcement-automation-config.sample.json -o out/latest-announcement.json
```

Check Python syntax after edits:

```bash
python3 -m py_compile scripts/generate_email_draft.py
```

## Expected data flow

### 1. Extraction

Input:

- copied Apple release text or markdown

Output fields should include, where available:

- `release_date`
- `product`
- `fixed_versions`
- `available_for`
- `reference_url`
- `update_url`
- `has_published_cves`

Important:

- the current extractor expects copied text/markdown, not raw Apple HTML
- if a fetch step is added later, convert HTML to clean text before parsing

### 2. Enrichment

Agents should enrich extracted data with internal operational context, for example:

- `affected_versions`
- `audience`
- `deadline`
- `notes`
- `support_contact`
- optional mail headers such as `from`, `to`, and `cc`

Do not guess internal fleet state unless the repository or user provides a source.

### 3. Rendering

The rendered draft should always prioritize:

- affected versions in the environment
- fixed target versions
- clear update procedure
- deadline and support path

Keep wording short and suitable for broad internal distribution.
Use a few restrained UTF-8 icons to guide attention to affected versions, actions, deadline, reference, and support.

## Editing guidance

- preserve plain-text friendliness in generated output
- keep output UTF-8 plain text only; do not introduce HTML or rich-text formatting
- prefer deterministic output over smart but unstable formatting
- keep templates and examples aligned with script behavior
- update `README.md` when workflow or commands change
- update `AGENTS.md` when project structure or agent expectations change

## Verification checklist

After script changes, agents should normally run:

1. `python3 -m py_compile scripts/generate_email_draft.py`
2. `python3 scripts/generate_email_draft.py extract examples/apple-security-releases.sample.txt`
3. `python3 scripts/generate_email_draft.py render examples/apple-security-announcement.sample.json`
4. `python3 scripts/generate_email_draft.py render-eml examples/apple-security-announcement.sample.json`
5. `python3 scripts/generate_email_draft.py render-ics examples/apple-security-announcement.sample.json`
6. `python3 scripts/generate_email_draft.py prepare-latest examples/announcement-automation-config.sample.json -o out/latest-announcement.json`

## Current limitations

- no direct MDM integration yet
- automatic Apple page fetching is present, but enrichment is still heuristic until MDM data is connected
- no HTML multipart email yet
- no direct send integration yet; generation and sending are intentionally separate

## Good future extensions

- import MDM export data and derive affected versions automatically
- generate `.eml` with recipients and optional HTML body
- build a cleaner parser for Apple page exports
- add a scheduled fetch-and-prepare workflow
