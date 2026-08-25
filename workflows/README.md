# Imported family-office workflows

This directory versions the institution-research, key-person, and image-enrichment workflows that were previously maintained as independent local directories. They are **not** part of the `foi` daily-brief state machine and must not be launched through `foi run` or `tools.daily_brief_scheduler`.

The code is split into:

- `family-offices/`: institution task coordinator plus research and image schedulers.
- `people/`: key-person coordinator, research scheduler, image scheduler, public-portrait scheduler, and Base sync utility.
- `skills/`: versioned copies of the five supporting Codex skills.

No database, report, image, log, backup, or runtime-state file is versioned here. Configure an execution environment explicitly before starting a worker:

```bash
export FO_RESEARCHER_DB_PATH=/absolute/path/to/family_offices.db
export PERSON_RESEARCHER_DB_PATH=/absolute/path/to/people.db
export PERSON_PEOPLE_BASE_TOKEN=...
export PERSON_PEOPLE_TABLE_ID=...
export PERSON_PUBLIC_PORTRAIT_BASE_TOKEN=...
export PERSON_PUBLIC_PORTRAIT_TABLE_ID=...
export PERSON_IMAGE_ARCHIVE_FOLDER_TOKEN=...
```

`FO_SKILL_ROOT` may override the default `workflows/skills` path when the skills are installed elsewhere.
