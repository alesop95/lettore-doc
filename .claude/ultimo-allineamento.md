# Ultimo allineamento dal template

<!-- generato da allinea-dal-template.py -->

Commit a monte: `f4436446f0d8469375abac0906ee060499ad5df1`. File interessati dalla passata: 33. Commit e push del progetto restano manuali.

| Esito | File |
|---|---|
| VECCHIO | `.claude/PROJECT-SYSTEM.md` |
| NUOVO | `.claude/rules/parita-client.md` |
| VECCHIO | `.claude/skills/riprendi/SKILL.md` |
| VECCHIO | `.claude/templates/AGENTS.md` |
| VECCHIO | `.claude/templates/agenti-terminale/README.md` |
| NUOVO | `.claude/templates/agenti-terminale/tests/test-codex-fine-sessione.ps1` |
| NUOVO | `.claude/templates/agenti-terminale/tests/test-installatori-idempotenti.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Avvia-Codex.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Installa-Claude.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Installa-Codex.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/Pulisci-Codex.ps1` |
| NUOVO | `.claude/templates/agenti-terminale/tools/codex-account.py` |
| NUOVO | `.claude/templates/agenti-terminale/tools/codex-fine-sessione.ps1` |
| VECCHIO | `.claude/templates/agenti-terminale/tools/merge-claude-settings.js` |
| NUOVO | `.claude/templates/parita-client.json` |
| MERGE | `.claude/templates/tools/README.md` |
| VECCHIO | `.claude/templates/tools/allinea-dal-template.py` |
| VECCHIO | `.claude/templates/tools/allinea-tutti.ps1` |
| VECCHIO | `.claude/templates/tools/check-raggiungibilita.py` |
| VECCHIO | `.claude/templates/tools/chiudi-sessione.ps1` |
| VECCHIO | `.claude/templates/tools/chiudi-sessione.sh` |
| NUOVO | `.claude/templates/tools/codex-parita.py` |
| NUOVO | `.claude/templates/tools/codex-ponte.py` |
| VECCHIO | `.claude/templates/tools/lezioni-template.py` |
| VECCHIO | `.claude/templates/tools/pulisci-scratchpad.py` |
| VECCHIO | `.claude/templates/tools/test-agenti-terminale.py` |
| NUOVO | `.claude/templates/tools/test-parita.py` |
| VECCHIO | `.claude/templates/tools/tests/test_codex_bridge.py` |
| NUOVO | `.claude/templates/tools/tests/test_parita_passata.py` |
| NUOVO | `.claude/templates/tools/verifica-parita.py` |
| VECCHIO | `tools/chiudi-sessione.ps1` |
| VECCHIO | `tools/chiudi-sessione.sh` |
| MERGE | `AGENTS.md` |

Conflitti ancora da risolvere: 0.

## Gate dei pacchetti

Gate dovuto: 106 voci del catalogo su 106 non sono mai state viste dal gate né decise (nessuna tornata registrata). La tornata la avvia /riprendi, oppure /gate-pacchetti.

La riga si ricalcola in ogni momento con `python .claude/templates/tools/verifica-pacchetti.py --gate`. Una tornata dovuta si dice al proprietario nella prima risposta della sessione, perché l'agente non può lanciare `/gate-pacchetti` da sé.

Voci mai viste: `academic-researcher`, `academix`, `agent-catalog`, `agenti-terminale`, `alignment`, `anatomy`, `andrej-karpathy-skills`, `anki-mcp`, `anonymization`, `anti-slop`, `arxiv-cli`, `automation-starter`, `blender-skills`, `book-bib-extract`, `book-to-skill`, `caveman`, `ccusage`, `claude-code-handoff`, `claude-code-router`, `claude-mem`, `code-context`, `code-simplifier`, `codebase-learning`, `codebase-memory-mcp`, `comandi-ragionamento`, `community-sources`, `context-mode`, `context7`, `craft-apps`, `cyber-lab`, `deepwiki-mcp`, `deepwiki-skill`, `dev-skills`, `diagram-design`, `diagrams`, `discord-mcp`, `doc-ingest`, `documentazione-didattica`, `docx-to-docs`, `drawio-skill`, `feynman`, `figma-mcp`, `fix-typography`, `gancio-globale`, `github-mcp`, `graphify`, `grc-skills`, `grobid`, `guardia-pubblicazione`, `hallmark`, `headroom`, `hermes-agent`, `hooks-starter`, `humanizer`, `impeccable`, `instradamento-modelli`, `knowledge-mcp`, `knowledge-wiki`, `latex`, `lavoro-a-lotti`, `learning-agent`, `linear-mcp`, `llm-local`, `matt-pocock-skills`, `md-unwrap`, `memoria-di-progetto`, `micro-passi`, `mods-claude-code`, `multiclaude`, `nimbalyst`, `notebooklm-bridge`, `openalex`, `operations-log`, `paperqa2`, `pipeline-app`, `playwright-mcp`, `ponytail`, `psmux`, `rea`, `readme-sync`, `refchecker-mcp`, `repomix`, `roadmap`, `rtk`, `scientific-skills`, `security-audit`, `semantic-scholar-mcp`, `sentry-mcp`, `serena`, `stack-profiles`, `stratega-impresa`, `subagent-template`, `superpowers`, `taste-skill`, `timeline-progetto`, `tmux-claude-hatch`, `vault-di-progetto`, `veeam-linux`, `vercel-mcp`, `verifica-link`, `voicestudio`, `voicestudio-mcp`, `voltagent-subagents`, `vps-baseline`, `wshobson-agents`, `zotero-mcp`.
