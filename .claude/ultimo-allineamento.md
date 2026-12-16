# Ultimo allineamento dal template

<!-- generato da allinea-dal-template.py -->

Commit a monte: `b50cbe847374c07b439bfbdb96a1bcd63c686f2a`. File interessati dalla passata: 34. Commit e push del progetto restano manuali.

| Esito | File |
|---|---|
| VECCHIO | `.claude/skills/analisi-codice/SKILL.md` |
| NUOVO | `.claude/skills/prove-che-misurano/FONTI-E-ARTEFATTI.md` |
| VECCHIO | `.claude/skills/prove-che-misurano/RIFERIMENTO.md` |
| MERGE | `.claude/templates/PACKAGES.md` |
| VECCHIO | `.claude/templates/analisi-codice/README.md` |
| VECCHIO | `.claude/templates/analisi-codice/tools/documento-estrai.py` |
| VECCHIO | `.claude/templates/analisi-codice/tools/documento-genera.py` |
| VECCHIO | `.claude/templates/analisi-codice/tools/ricerca.py` |
| VECCHIO | `.claude/templates/analisi-codice/tools/sorgenti.py` |
| VECCHIO | `.claude/templates/anonymization/README.md` |
| VECCHIO | `.claude/templates/anonymization/tools/Test-Anonymization.py` |
| NUOVO | `.claude/templates/anonymization/tools/test_eccezioni.py` |
| NUOVO | `.claude/templates/documento-stampa/README.md` |
| NUOVO | `.claude/templates/documento-stampa/tools/documento-stampa.py` |
| VECCHIO | `.claude/templates/fix-typography/tools/fix-accents.py` |
| VECCHIO | `.claude/templates/fix-typography/tools/fix-missing-accents.py` |
| VECCHIO | `.claude/templates/fix-typography/tools/test-tipografia.py` |
| VECCHIO | `.claude/templates/fonti-a-monte.json` |
| VECCHIO | `.claude/templates/fonti-a-monte.md` |
| VECCHIO | `.claude/templates/learning-agent/LEARNER_PROFILE.md` |
| VECCHIO | `.claude/templates/learning-agent/README.md` |
| VECCHIO | `.claude/templates/lezioni-recepite.json` |
| VECCHIO | `.claude/templates/parita-client.json` |
| VECCHIO | `.claude/templates/riferimento-voci.json` |
| VECCHIO | `.claude/templates/tools/allinea-dal-template.py` |
| VECCHIO | `.claude/templates/tools/check-copie-modelli.py` |
| VECCHIO | `.claude/templates/tools/render-diagrams.mjs` |
| NUOVO | `.claude/templates/tools/tema_progetto.py` |
| VECCHIO | `.claude/templates/tools/tests/test_package_instances.py` |
| VECCHIO | `.claude/templates/tools/verifica-pacchetti.py` |
| VECCHIO | `.claude/templates/verifica-link/README.md` |
| VECCHIO | `tools/fix-accents.py` |
| VECCHIO | `tools/fix-missing-accents.py` |
| VECCHIO | `tools/test-tipografia.py` |

Conflitti ancora da risolvere: 2.

- `.claude/templates/tools/allinea-tutti.ps1`
- `AGENTS.md`

## Gate dei pacchetti

Gate dovuto: 107 voci del catalogo su 107 non sono mai state viste dal gate né decise (nessuna tornata registrata). La tornata la avvia /riprendi, oppure /gate-pacchetti.

La riga si ricalcola in ogni momento con `python .claude/templates/tools/verifica-pacchetti.py --gate`. Una tornata dovuta si dice al proprietario nella prima risposta della sessione, perché l'agente non può lanciare `/gate-pacchetti` da sé.

Voci mai viste: `academic-researcher`, `academix`, `agent-catalog`, `agenti-terminale`, `alignment`, `anatomy`, `andrej-karpathy-skills`, `anki-mcp`, `anonymization`, `anti-slop`, `arxiv-cli`, `automation-starter`, `blender-skills`, `book-bib-extract`, `book-to-skill`, `caveman`, `ccusage`, `claude-code-handoff`, `claude-code-router`, `claude-mem`, `claude-seo`, `code-context`, `code-simplifier`, `codebase-learning`, `codebase-memory-mcp`, `comandi-ragionamento`, `community-sources`, `context-mode`, `context7`, `craft-apps`, `cyber-lab`, `deepwiki-mcp`, `deepwiki-skill`, `dev-skills`, `diagram-design`, `diagrams`, `discord-mcp`, `doc-ingest`, `documentazione-didattica`, `docx-to-docs`, `drawio-skill`, `feynman`, `figma-mcp`, `fix-typography`, `gancio-globale`, `github-mcp`, `graphify`, `grc-skills`, `grobid`, `guardia-pubblicazione`, `hallmark`, `headroom`, `hermes-agent`, `hooks-starter`, `humanizer`, `impeccable`, `instradamento-modelli`, `knowledge-mcp`, `knowledge-wiki`, `latex`, `lavoro-a-lotti`, `learning-agent`, `linear-mcp`, `llm-local`, `matt-pocock-skills`, `md-unwrap`, `memoria-di-progetto`, `micro-passi`, `mods-claude-code`, `multiclaude`, `nimbalyst`, `notebooklm-bridge`, `openalex`, `operations-log`, `paperqa2`, `pipeline-app`, `playwright-mcp`, `ponytail`, `psmux`, `rea`, `readme-sync`, `refchecker-mcp`, `repomix`, `roadmap`, `rtk`, `scientific-skills`, `security-audit`, `semantic-scholar-mcp`, `sentry-mcp`, `serena`, `stack-profiles`, `stratega-impresa`, `subagent-template`, `superpowers`, `taste-skill`, `timeline-progetto`, `tmux-claude-hatch`, `vault-di-progetto`, `veeam-linux`, `vercel-mcp`, `verifica-link`, `voicestudio`, `voicestudio-mcp`, `voltagent-subagents`, `vps-baseline`, `wshobson-agents`, `zotero-mcp`.
