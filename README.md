# Oscar's Claude Plugins

Personal Claude Code plugins synced across machines.

## Setup on a new machine

1. Clone this repo:
   ```bash
   git clone https://github.com/oscarlevin/claude-plugins ~/claude-plugins
   ```

2. Register as a Claude Code marketplace — run this once:
   ```bash
   /plugin marketplace add oscarlevin-plugins github:oscarlevin/claude-plugins
   ```
   Or manually add to `~/.claude/plugins/known_marketplaces.json` (see below).

3. Install your skills bundle:
   ```
   /plugin install my-skills@oscarlevin-plugins
   ```

## Adding a new skill

1. Create a directory under `plugins/my-skills/skills/your-skill-name/`
2. Add a `SKILL.md` with the frontmatter (`name`, `description`) and skill content
3. Commit and push
4. Run `/plugin update` on each machine

## Structure

```
plugins/
└── my-skills/              # Personal skills bundle
    ├── .claude-plugin/
    │   └── plugin.json
    └── skills/
        └── your-skill/
            └── SKILL.md
```

## Manual marketplace registration

If `/plugin marketplace add` isn't available, add this to `~/.claude/plugins/known_marketplaces.json`:

```json
{
  "oscarlevin-plugins": {
    "source": {
      "source": "github",
      "repo": "oscarlevin/claude-plugins"
    },
    "installLocation": "/home/oscar/.claude/plugins/marketplaces/oscarlevin-plugins"
  }
}
```
