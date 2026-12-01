#!/usr/bin/env python3
"""Toglie file e cartelle temporanei dentro lo scratchpad di una sessione di Claude Code o di Codex.

La regola `.claude/rules/artefatti-temporanei.md` chiede a ogni sessione di cancellare i propri
temporanei appena finito il lavoro, scratchpad compreso, e il wipe di fine sessione resta la rete
di sicurezza. Il modello di `settings.json` dei progetti nega `rm -rf` per buone ragioni, e una
regola di permesso con caratteri jolly sul percorso dello scratchpad non è una difesa: un comando
come `rm -rf / x/Temp/claude/a/scratchpad/b` le corrisponderebbe. Per questo il permesso si dà a
questo strumento, e il perimetro lo controlla lui: ogni percorso, risolto senza seguire
collegamenti verso l'esterno, deve stare strettamente dentro una cartella `scratchpad` che sta a
sua volta sotto `<temporanei>/claude/`. Fuori da li' si ferma senza toccare niente.

Dal 2026-11-30 vale identico per Codex, che uno scratchpad di sessione non lo assegna: lo crea il
ponte degli hook all'avvio, `codex-ponte.py`, in `<temporanei>/codex/<progetto>/<sessione>/scratchpad`,
e lo dichiara all'agente come fa Claude Code. Lo strumento accetta quindi le due radici, con la
stessa forma, e il permesso per lanciarlo in Codex e' la regola `prefix_rule` che
`Installa-Codex.ps1` scrive in `<CODEX_HOME>/rules/template.rules`.

    python .claude/templates/tools/pulisci-scratchpad.py <percorso> [<percorso> ...]
    python .claude/templates/tools/pulisci-scratchpad.py --a-vuoto <percorso>
    python .claude/templates/tools/pulisci-scratchpad.py --autotest

Lo strumento non sa distinguere lo scratchpad della propria sessione da quello di un'altra: la
regola chiede all'agente di passare soltanto percorsi della propria, che il client gli dichiara.
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile


CLIENT = ('claude', 'codex')


def radice_claude(base=None, client='claude'):
    return Path(os.path.realpath(base or os.path.join(tempfile.gettempdir(), client)))


def dentro_scratchpad(percorso, base=None):
    """Il percorso risolto, se sta strettamente dentro <base>/<progetto>/<sessione>/scratchpad/; altrimenti None.

    Senza base si accettano le radici dei due client, <temporanei>/claude e <temporanei>/codex."""
    reale = Path(os.path.realpath(percorso))
    for radice in ([radice_claude(base)] if base else [radice_claude(client=c) for c in CLIENT]):
        try:
            parti = reale.relative_to(radice).parts
        except ValueError:
            continue
        # <progetto>/<sessione>/scratchpad/<almeno un elemento>
        if len(parti) < 4 or parti[2] != 'scratchpad' or any(p in ('', '.', '..') for p in parti):
            return None
        return reale
    return None


def togli(percorsi, a_vuoto=False, base=None):
    fuori = [p for p in percorsi if dentro_scratchpad(p, base) is None]
    if fuori:
        for p in fuori:
            print('fuori perimetro, niente rimosso: %s' % p, file=sys.stderr)
        return 2
    tolti = 0
    for p in percorsi:
        reale = dentro_scratchpad(p, base)
        if not os.path.lexists(reale):
            continue
        if a_vuoto:
            print('[a vuoto] toglierei %s' % reale)
        elif os.path.isdir(reale) and not os.path.islink(reale):
            shutil.rmtree(reale)
        else:
            os.remove(reale)
        tolti += 1
    print('%s %d elementi dallo scratchpad.' % ('Da togliere' if a_vuoto else 'Tolti', tolti))
    return 0


def autotest():
    casi = falliti = 0

    def atteso(nome, cond):
        nonlocal casi, falliti
        casi += 1
        if not cond:
            falliti += 1
        print('  %s %s' % ('ok    ' if cond else 'FALLITO', nome))

    with tempfile.TemporaryDirectory(prefix='pulisci-scratchpad-prova-') as tmp:
        base = Path(tmp) / 'claude'
        sp = base / '0123456789abcdef' / 'aaaaaaaa-1111' / 'scratchpad'
        (sp / 'prova' / 'sotto').mkdir(parents=True)
        (sp / 'file.txt').write_text('x')
        fuori = Path(tmp) / 'progetto'
        fuori.mkdir()
        (fuori / 'tenere.txt').write_text('x')
        atteso('la cartella scratchpad stessa è fuori perimetro', togli([str(sp)], base=base) == 2 and sp.exists())
        atteso('un percorso fuori da claude/ è rifiutato', togli([str(fuori)], base=base) == 2 and (fuori / 'tenere.txt').exists())
        atteso('una risalita con .. è rifiutata', togli([str(sp / '..' / '..' / '..' / '..' / 'progetto')], base=base) == 2 and fuori.exists())
        atteso('un elenco misto non toglie niente', togli([str(sp / 'file.txt'), str(fuori)], base=base) == 2 and (sp / 'file.txt').exists())
        atteso('a vuoto non toglie', togli([str(sp / 'prova')], a_vuoto=True, base=base) == 0 and (sp / 'prova').exists())
        atteso('toglie cartella e file dentro lo scratchpad', togli([str(sp / 'prova'), str(sp / 'file.txt')], base=base) == 0 and not (sp / 'prova').exists() and not (sp / 'file.txt').exists() and sp.exists())
        atteso('un percorso già assente non è un errore', togli([str(sp / 'prova')], base=base) == 0)
    # le due radici reali, senza base: Codex ha la stessa forma di Claude Code
    for client in CLIENT:
        radice = radice_claude(client=client)
        atteso("lo scratchpad di %s e' nel perimetro" % client,
               dentro_scratchpad(os.path.join(str(radice), 'p', 's', 'scratchpad', 'f.txt')) is not None)
        atteso("la radice di %s da sola e' fuori perimetro" % client, dentro_scratchpad(str(radice)) is None)
    atteso("un terzo client sotto i temporanei e' fuori perimetro",
           dentro_scratchpad(os.path.join(tempfile.gettempdir(), 'altro', 'p', 's', 'scratchpad', 'f')) is None)
    print('pulisci-scratchpad: %d casi, %d falliti' % (casi, falliti))
    return 1 if falliti else 0


def main(argv):
    if argv[:1] == ['--autotest']:
        return autotest()
    a_vuoto = '--a-vuoto' in argv
    percorsi = [a for a in argv if a != '--a-vuoto']
    if not percorsi:
        print(__doc__)
        return 2
    return togli(percorsi, a_vuoto=a_vuoto)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
