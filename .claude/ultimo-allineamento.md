# Ultimo allineamento dal template

<!-- generato da allinea-dal-template.py -->

Commit a monte: `b3b34588446ac47df3da60a05f48be4a3ba138e8`. File interessati dalla passata: 21. Commit e push del progetto restano manuali.

| Esito | File |
|---|---|
| VECCHIO | `.claude/PROJECT-SYSTEM.md` |
| VECCHIO | `.claude/norme/chat-non-e-memoria.md` |
| VECCHIO | `.claude/rules/chat-non-e-memoria.md` |
| MERGE | `.claude/skills/craft-apps/SKILL.md` |
| NUOVO | `.claude/skills/riprendi/CONSEGNE.md` |
| VECCHIO | `.claude/skills/riprendi/SKILL.md` |
| VECCHIO | `.claude/templates/AGENTS.md` |
| VECCHIO | `.claude/templates/CLAUDE.md` |
| VECCHIO | `.claude/templates/craft-apps/tools/craft-apps.py` |
| VECCHIO | `.claude/templates/craft-apps/tools/craft_apps_comune.py` |
| VECCHIO | `.claude/templates/craft-apps/tools/test-craft-apps.py` |
| VECCHIO | `.claude/templates/hooks-starter/hooks/apertura-sessione.ps1` |
| VECCHIO | `.claude/templates/hooks-starter/hooks/apertura-sessione.sh` |
| VECCHIO | `.claude/templates/parita-client.json` |
| NUOVO | `.claude/templates/tools/consegne-progetto.py` |
| NUOVO | `.claude/templates/tools/test-apertura-consegne.py` |
| VECCHIO | `.claude/templates/tools/test-parita.py` |
| NUOVO | `.claude/templates/tools/test_consegne.py` |
| VECCHIO | `.claude/templates/tools/verifica-ripresa.py` |
| VECCHIO | `tools/verifica-ripresa.py` |
| SUPERATO | `AGENTS.md` |

Conflitti ancora da risolvere: 0.

## Gate dei pacchetti

Gate dovuto: 107 voci del catalogo su 107 non sono mai state viste dal gate né decise (nessuna tornata registrata). La tornata la avvia /riprendi, oppure /gate-pacchetti.

La riga si ricalcola in ogni momento con `python .claude/templates/tools/verifica-pacchetti.py --gate`. Una tornata dovuta si dice al proprietario nella prima risposta della sessione, perché l'agente non può lanciare `/gate-pacchetti` da sé.

Voci mai viste: `academic-researcher`, `academix`, `agent-catalog`, `agenti-terminale`, `alignment`, `anatomy`, `andrej-karpathy-skills`, `anki-mcp`, `anonymization`, `anti-slop`, `arxiv-cli`, `automation-starter`, `blender-skills`, `book-bib-extract`, `book-to-skill`, `caveman`, `ccusage`, `claude-code-handoff`, `claude-code-router`, `claude-mem`, `claude-seo`, `code-context`, `code-simplifier`, `codebase-learning`, `codebase-memory-mcp`, `comandi-ragionamento`, `community-sources`, `context-mode`, `context7`, `craft-apps`, `cyber-lab`, `deepwiki-mcp`, `deepwiki-skill`, `dev-skills`, `diagram-design`, `diagrams`, `discord-mcp`, `doc-ingest`, `documentazione-didattica`, `docx-to-docs`, `drawio-skill`, `feynman`, `figma-mcp`, `fix-typography`, `gancio-globale`, `github-mcp`, `graphify`, `grc-skills`, `grobid`, `guardia-pubblicazione`, `hallmark`, `headroom`, `hermes-agent`, `hooks-starter`, `humanizer`, `impeccable`, `instradamento-modelli`, `knowledge-mcp`, `knowledge-wiki`, `latex`, `lavoro-a-lotti`, `learning-agent`, `linear-mcp`, `llm-local`, `matt-pocock-skills`, `md-unwrap`, `memoria-di-progetto`, `micro-passi`, `mods-claude-code`, `multiclaude`, `nimbalyst`, `notebooklm-bridge`, `openalex`, `operations-log`, `paperqa2`, `pipeline-app`, `playwright-mcp`, `ponytail`, `psmux`, `rea`, `readme-sync`, `refchecker-mcp`, `repomix`, `roadmap`, `rtk`, `scientific-skills`, `security-audit`, `semantic-scholar-mcp`, `sentry-mcp`, `serena`, `stack-profiles`, `stratega-impresa`, `subagent-template`, `superpowers`, `taste-skill`, `timeline-progetto`, `tmux-claude-hatch`, `vault-di-progetto`, `veeam-linux`, `vercel-mcp`, `verifica-link`, `voicestudio`, `voicestudio-mcp`, `voltagent-subagents`, `vps-baseline`, `wshobson-agents`, `zotero-mcp`.
