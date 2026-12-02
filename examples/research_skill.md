# Research Publisher Skill (Distilled Editorial Playbook)

This skill file is injected into drafting prompts and updated via `distill-pr` whenever a
human-reviewed PR revision is merged. Keep rules concise, verifiable, and general across papers.

## Core Extraction Checklist

1. **Match the primary entity first**: Target an existing wiki page when its primary entity matches the paper's studied intervention; only propose `create_new` when no candidate matches and direct findings exist.
2. **Extract rich body evidence**: Capture distinct quantitative/mechanistic findings (dosages, durations, sample sizes, pathways, p-values) from Results and body sections, not just the Abstract.
3. **Skip non-evidence**: Never emit review meta-text ("this review discusses", "being summarized"), study aims, or statistical housekeeping (PRISMA counts, funnel plots).
4. **Verbatim quote grounding & abbreviation expansion**: Copy `source_quote` verbatim from `SOURCE_PACKET`, and expand paper-defined abbreviations to the full entity name in visible bullet `text`.
5. **Strict species & property scoping**: Keep animal/model cues explicit in every preclinical bullet (`In diabetic rats, ...`) and place bullets under descriptive property `###` subsections.

<!-- DISTILLED_LESSONS_START -->
<!-- Distilled lessons from merged human-reviewed PR revisions are appended below. -->
<!-- DISTILLED_LESSONS_END -->
