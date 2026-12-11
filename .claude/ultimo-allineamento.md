# Ultimo allineamento dal template

<!-- generato da allinea-dal-template.py -->

Commit a monte: `c0bd16e3df01c300e0bdfcf547610463763dde97`. File interessati dalla passata: 51. Commit e push del progetto restano manuali.

| Esito | File |
|---|---|
| VECCHIO | `.claude/PROJECT-SYSTEM.md` |
| MERGE | `.claude/skills/craft-apps/SKILL.md` |
| VECCHIO | `.claude/skills/identita-git/RIFERIMENTO.md` |
| VECCHIO | `.claude/skills/init-project-system/SKILL.md` |
| VECCHIO | `.claude/skills/prove-che-misurano/RIFERIMENTO.md` |
| VECCHIO | `.claude/templates/AGENTS.md` |
| VECCHIO | `.claude/templates/CLAUDE.md` |
| MERGE | `.claude/templates/PACKAGES.md` |
| VECCHIO | `.claude/templates/academic-researcher/RICOGNIZIONE-FEYNMAN.md` |
| VECCHIO | `.claude/templates/agenti-terminale/README.md` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Installa-Agenti.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Installa-Claude.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Installa-Comandi.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Posta-Sessioni.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Pulisci-Codex.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/merge-claude-settings.js` |
| NUOVO | `.claude/templates/agenti-terminale/tools/posta-hook.py` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/posta-sessioni.py` |
| VECCHIO | `.claude/templates/analisi-codice/README.md` |
| VECCHIO | `.claude/templates/analisi-codice/assets/documento.css` |
| VECCHIO | `.claude/templates/analisi-codice/tools/documento-estrai.py` |
| VECCHIO | `.claude/templates/analisi-codice/tools/documento-genera.py` |
| VECCHIO | `.claude/templates/comandi-ragionamento/skills/artefatto/SKILL.md` |
| MERGE | `.claude/templates/craft-apps/README.md` |
| NUOVO | `.claude/templates/craft-apps/stili/design-system-lavoro.esempio.json` |
| VECCHIO | `.claude/templates/craft-apps/tools/craft-documento.py` |
| VECCHIO | `.claude/templates/documentazione-didattica/tools/lint-didattica.py` |
| VECCHIO | `.claude/templates/fonti-a-monte.json` |
| VECCHIO | `.claude/templates/fonti-a-monte.md` |
| VECCHIO | `.claude/templates/lezioni-recepite.json` |
| VECCHIO | `.claude/templates/parita-client.json` |
| VECCHIO | `.claude/templates/readme-sync/githooks/pre-commit.d/identita-personali` |
| NUOVO | `.claude/templates/readme-sync/githooks/pre-commit.d/segreti` |
| VECCHIO | `.claude/templates/riferimento-voci.json` |
| VECCHIO | `.claude/templates/tools/README.md` |
| VECCHIO | `.claude/templates/tools/chiudi-sessione.ps1` |
| VECCHIO | `.claude/templates/tools/chiudi-sessione.sh` |
| VECCHIO | `.claude/templates/tools/codex-ponte.py` |
| VECCHIO | `.claude/templates/tools/identita-forme-ammesse.txt` |
| NUOVO | `.claude/templates/tools/presidio-segreti.py` |
| NUOVO | `.claude/templates/tools/riscrittura-storia.py` |
| VECCHIO | `.claude/templates/tools/scrub-claude-json.js` |
| VECCHIO | `.claude/templates/tools/session-end-wipe.ps1` |
| VECCHIO | `.claude/templates/tools/session-end-wipe.sh` |
| VECCHIO | `.claude/templates/tools/stato-template.py` |
| VECCHIO | `.claude/templates/tools/test-identita-personali.py` |
| VECCHIO | `.claude/templates/tools/test-parita.py` |
| VECCHIO | `.claude/templates/tools/tests/test_session_alignment.py` |
| RIMOSSO | `.claude/templates/craft-apps/stili/aziendale-design-system.esempio.json` |
| VECCHIO | `tools/chiudi-sessione.ps1` |
| VECCHIO | `tools/chiudi-sessione.sh` |

Conflitti ancora da risolvere: 2.

`.claude/templates/tools/allinea-tutti.ps1` `AGENTS.md`

## Gate dei pacchetti

Gate dovuto: 107 voci del catalogo su 107 non sono mai state viste dal gate né decise (nessuna tornata registrata). La tornata la avvia /riprendi, oppure /gate-pacchetti.

La riga si ricalcola in ogni momento con `python .claude/templates/tools/verifica-pacchetti.py --gate`. Una tornata dovuta si dice al proprietario nella prima risposta della sessione, perché l'agente non può lanciare `/gate-pacchetti` da sé.

Voci mai viste: `academic-researcher`, `academix`, `agent-catalog`, `agenti-terminale`, `alignment`, `anatomy`, `andrej-karpathy-skills`, `anki-mcp`, `anonymization`, `anti-slop`, `arxiv-cli`, `automation-starter`, `blender-skills`, `book-bib-extract`, `book-to-skill`, `caveman`, `ccusage`, `claude-code-handoff`, `claude-code-router`, `claude-mem`, `claude-seo`, `code-context`, `code-simplifier`, `codebase-learning`, `codebase-memory-mcp`, `comandi-ragionamento`, `community-sources`, `context-mode`, `context7`, `craft-apps`, `cyber-lab`, `deepwiki-mcp`, `deepwiki-skill`, `dev-skills`, `diagram-design`, `diagrams`, `discord-mcp`, `doc-ingest`, `documentazione-didattica`, `docx-to-docs`, `drawio-skill`, `feynman`, `figma-mcp`, `fix-typography`, `gancio-globale`, `github-mcp`, `graphify`, `grc-skills`, `grobid`, `guardia-pubblicazione`, `hallmark`, `headroom`, `hermes-agent`, `hooks-starter`, `humanizer`, `impeccable`, `instradamento-modelli`, `knowledge-mcp`, `knowledge-wiki`, `latex`, `lavoro-a-lotti`, `learning-agent`, `linear-mcp`, `llm-local`, `matt-pocock-skills`, `md-unwrap`, `memoria-di-progetto`, `micro-passi`, `mods-claude-code`, `multiclaude`, `nimbalyst`, `notebooklm-bridge`, `openalex`, `operations-log`, `paperqa2`, `pipeline-app`, `playwright-mcp`, `ponytail`, `psmux`, `rea`, `readme-sync`, `refchecker-mcp`, `repomix`, `roadmap`, `rtk`, `scientific-skills`, `security-audit`, `semantic-scholar-mcp`, `sentry-mcp`, `serena`, `stack-profiles`, `stratega-impresa`, `subagent-template`, `superpowers`, `taste-skill`, `timeline-progetto`, `tmux-claude-hatch`, `vault-di-progetto`, `veeam-linux`, `vercel-mcp`, `verifica-link`, `voicestudio`, `voicestudio-mcp`, `voltagent-subagents`, `vps-baseline`, `wshobson-agents`, `zotero-mcp`.
