---
KEYWORD_EN: CozyVTT,ForAI,Documentation,Index,SourceOfTruth
KEYWORD_CN: 虚拟桌面,开发文档,文档索引,权威来源
---

# Documentation index

**Use the AI entry for reading order, the conventions for development rules, and SPEC for tool contracts.** This index lists documents and their roles; it does not duplicate procedures or API tables.

## Repository documents

| Document | Role |
|---|---|
| [AGENTS.md](../AGENTS.md) | Thin repository entry requiring every AI developer to read the AI entry before starting work |
| [ForAI/00_AI_Readme.md](00_AI_Readme.md) | Project orientation, real repository paths, task routing, and links to mandatory rules |
| [ForAI/00_Index.md](00_Index.md) | Document inventory and source locations; this file |
| [ForAI/Coding_Conventions.md](Coding_Conventions.md) | Six general rules, 19 project-specific invariants, and tool/release/upstream/document maintenance workflows |
| [ForAI/TDQS_Quality_Report.md](TDQS_Quality_Report.md) | v0.3.0 metadata coverage, annotation rationale, accuracy audit, and verification limits |
| [ForAI/overlap-eval-20260921.md](overlap-eval-20260921.md) | Evidence review of TDQS overlap pairs, description proposals, Tool Count calibration, and token inspection completeness; no tool changes implemented |
| [SPEC.md](../SPEC.md) | Canonical intended bridge behavior, including 44-tool schemas/channels and compatibility/fallback contracts |
| [README.md](../README.md) | English user-facing usage guide: installation, presets, feature list, compatibility, configuration, testing, and troubleshooting |
| [README.zh-CN.md](../README.zh-CN.md) | Chinese translation of the user guide with identical section structure; not a competing source of API contracts |
| [CHANGELOG.md](../CHANGELOG.md) | Keep a Changelog release history, dated breaking/added/changed/fixed notes, and recorded verification scope |

The package version and dependency facts live in [pyproject.toml](../pyproject.toml) and [uv.lock](../uv.lock). Current implementation and [tests/](../tests/) supply observable behavior and regression coverage. See [evidence precedence](Coding_Conventions.md#p13-evidence-and-source-precedence) before resolving a conflict among these sources.

## Local research and authoring sources

- **Primary pinned upstream baseline (`v0.7.0`)**: [CozyVTT v1.8.2](https://github.com/CheekyChinchilla/CozyVTT/releases/tag/v1.8.2), commit `eb73dd8af1634365577eb0cff098fa28a2ea32f1` (published `2026-12-11`), compared offline against `v1.5.3` (`1dd6bcc`) across `backend/docs` (`API_DOCUMENTATION.yaml` 161→201 REST operations matching Express 201/201; `WEBSOCKET_DOCUMENTATION.md` 91→105 event entries), `docs/api-changes/1.5.4.md`–`1.8.2.md`, and `backend/src`. Offline source review and mock contract suite only — no live `v1.8.2` smoke run performed.
- Historical 2026-10-23 sweep (`v0.6.0`/`v0.6.1`): `work/codex-sweep-2026-10-23/reports/cozyvtt-mcp.md` in the Hermes data directory, with pinned `v1.5.0`/`v1.5.3` source and complete `backend/docs` diffs in its `cozyvtt-mcp-evidence/` sibling directory. Public version identity: [CozyVTT v1.5.3](https://github.com/CheekyChinchilla/CozyVTT/releases/tag/v1.5.3), revision `1dd6bccd536afe1defc48dfc42378653e86d6343`. Selected regressions do not establish full live compatibility.
- Historical `v1.5.0` adaptation design (`v0.5.0`, last live-smoked baseline): `cozyvtt-mcp-upgrade-v1.5.0/design.md` in the sibling project directory; pinned upstream docs/source at `v1.5.0` (`b03e287`) and `v1.4.0` historical comparison.

These are real paths in the current research workspace, **not bundled repository files**. Another checkout may not have them. If needed evidence is unavailable, record `UNCERTAIN` and the missing source; do not invent its contents or access a live instance without authorization.

| Source | Role and limitations |
|---|---|
| ForAI authoring guide: `projects/forai-docs/ai_doc_guide.md` in the Hermes data directory | UTF-8, optional numeric prefix plus Pascal_Case filenames, keyword front matter, conclusion-first writing, and cross-reference discipline; this repository uses the task-authorized Git workflow, not the guide's host-specific Perforce paths |
| 2026-09-08 Codex review: `docs/codex-review-cozyvtt-mcp.md` in the Hermes data directory | Historical failure scenarios behind the invariants; its old line numbers and findings are not a statement of current implementation status |
| R1 adaptation report: `docs/cozyvtt-v1.4.0-adaptation.md` in the Hermes data directory | Evidence-backed v1.2.2→v1.4.0 REST/WS research; section 11 was an implementation proposal, superseded where current SPEC and approved decisions differ |
| v1.2.2 REST snapshot: `cache/cozyvtt-api-v1.2.2/API_DOCUMENTATION.yaml` in the Hermes data directory | Old API documentation for comparison; not proof of the old server implementation |
| v1.2.2 WS snapshot: `cache/cozyvtt-api-v1.2.2/WEBSOCKET_DOCUMENTATION.md` in the Hermes data directory | Old event documentation; check actual handlers before treating examples as wire contracts |
| v1.4.0 documentation: `cache/CozyVTT-v1.4.0/backend/docs/` in the Hermes data directory | Historical REST/WS documentation to diff before adapting the bridge |
| v1.4.0 server source: `cache/CozyVTT-v1.4.0/backend/src/` in the Hermes data directory | Historical implementation evidence: routes, middleware, validators, services, and socket handlers |

Maintain this inventory when adding, removing, or renaming documents, following [P17](Coding_Conventions.md#p17-english-and-document-navigation). Do not copy the full tool table or the R1 report into ForAI.
