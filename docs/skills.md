# Local skills

Teach Companion a repeatable workflow without changing its core. A skill is a directory containing `SKILL.md`, plus optional text references. It does not install code or grant permissions.

## Add a skill

Create a directory you control:

```text
my-skills/
  release-check/
    SKILL.md
    checklist.txt
```

Write `SKILL.md`:

```markdown
---
name: release-check
description: Review a small project before a release.
---
Read the project's test command and changelog.
Ask before running commands or editing files.
Report passing checks separately from untested behavior.
Use checklist.txt for the checklist.
```

Add the absolute path to `my-skills` under Advanced's skill directories. Companion searches only that directory and its immediate child directories. It does not search your home folder or silently load repository instructions.

Then ask: “Use the release-check skill to review this project.” Companion can discover the skill with `skill_list`, read it with `skill_read` and load a relative text reference when needed. It still uses the normal tools and approval controls to do the work.

## Save a workflow

Ask “Save this review process as a skill.” Companion proposes the skill's name, description and instructions through `skill_save`. Saving requires approval. Nothing runs when the skill is saved. It lives in the state's `learned-skills` directory, with the originating task recorded in local metadata.

To replace a saved skill, Companion must read its current digest and include that digest in the approved update. A changed file is rejected for review. Review learned skills before sharing them, especially workflows that contain project details.

## Readiness

Declare optional prerequisites as comma-separated scalar values:

```yaml
requires_bins: git, python3
requires_os: darwin, linux
requires_config: browser_enabled
```

Discovery checks executable availability, the current OS and whether the named settings are configured. It does not expose setting values or run installation commands. Missing prerequisites are reported in the catalog and prevent loading. A configured setting does not prove that the remote service is reachable. Duplicate skill names are rejected rather than silently selecting one.

## Format and limits

- Names use lowercase letters, digits, hyphens or underscores, up to 64 characters.
- Optional front matter supports scalar `name`, `description`, `requires_bins`, `requires_os` and `requires_config`. YAML objects, execution hooks and installation directives are not interpreted.
- Each file must be regular UTF-8 text, at most 64 KiB.
- Discovery loads at most 100 skills and examines at most 1,000 directory entries.
- Linked child directories are not traversed. File links cannot escape the configured directory. Relative resources must stay inside their skill directory.
- Changing a skill or one of its text resources after discovery requires refreshing the skill list before loading it. The discovered resource manifest binds each relative path to its content digest. Refreshing records new content; it is not a security review or a signature from a trusted publisher.
- Each bundle is limited to 64 text files and 1 MiB. Hidden resources and symbolic links are excluded. No more than 1,000 entries are visited.
- `skill_list` defaults to a 12,000-character catalog budget. A query prioritizes matching names and descriptions. The response reports how many entries were omitted; it never silently loads their instructions.

## Trust

Only add directories you trust and control. A skill is reference material, not a higher-priority instruction. It cannot change the selected provider, approve its own commands, enable a disconnected tool or expand a child agent's access. Referenced scripts are never executed merely because they exist in a skill directory.

This is a local text-skill interface, not an OpenClaw plugin runtime or marketplace. Some OpenClaw-style `SKILL.md` files may be useful after review, but hooks, metadata and tool-specific instructions are not guaranteed compatible. When adapting somebody else's skill, retain its license and attribution.

The discovery and trust-boundary design is informed by [OpenClaw's skill documentation](https://docs.openclaw.ai/tools/skills). The implementation is original and imports no upstream framework.
