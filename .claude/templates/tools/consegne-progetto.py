#!/usr/bin/env python3
"""Consegne e incarichi del progetto, indipendenti da account e sessioni.

Solo file locali; nessuna esecuzione dei messaggi, sincronizzazione o operazione Git
di scrittura. I contenuti versionati devono essere anonimizzati dall'autore.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import uuid

STORE = '.claude/memory/consegne'
LIMIT = 131072
ID = re.compile(r'^[a-f0-9]{32}$')


class Invalid(ValueError):
    pass


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def within(root, rel):
    if not isinstance(rel, str) or not rel or '\\' in rel or ':' in rel:
        raise Invalid('percorso_relativo_non_valido')
    pure = PurePosixPath(rel)
    if not pure.parts or pure.is_absolute() or '..' in pure.parts or rel != pure.as_posix():
        raise Invalid('percorso_fuori_progetto')
    if pure.parts[0] == '.git':
        raise Invalid('metadati_git_non_ammessi')
    path = root / rel
    if not path.resolve().is_relative_to(root):
        raise Invalid('percorso_fuori_progetto')
    return path


def read(path):
    if path.stat().st_size > LIMIT or path.is_symlink():
        raise Invalid('file_non_ammesso')
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise Invalid('oggetto_json_richiesto')
    return data


def text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 16000:
        raise Invalid('testo_richiesto_o_troppo_lungo')
    return value


def check_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Invalid('identificativo_non_valido')
    return value


def base_record(kind):
    return {'schema': 'project-handoff-1', 'tipo': kind, 'id': uuid.uuid4().hex,
            'creato_utc': datetime.now(timezone.utc).isoformat()}


def publish(root, folder, data):
    directory = within(root, STORE + ('/' + folder if folder else ''))
    directory.mkdir(parents=True, exist_ok=True)
    final = directory / (check_id(data['id']) + '.json')
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if len(raw) > LIMIT:
        raise Invalid('consegna_troppo_grande')
    temp = directory / ('.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('xb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if final.exists():
            raise Invalid('record_gia_presente')
        os.rename(temp, final)
    finally:
        if temp.exists():
            temp.unlink()
    return {'id': data['id'], 'percorso': final.relative_to(root).as_posix(), 'sha256': sha(final)}


@contextmanager
def locked(root):
    lock = within(root, '_notes/consegne-progetto.lock')
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        lock.mkdir()
    except FileExistsError:
        raise Invalid('lock_esistente_verificare_prima_di_riprovare') from None
    try:
        yield
    finally:
        lock.rmdir()


def records(root, folder, kind, errors):
    directory = within(root, STORE + ('/' + folder if folder else ''))
    result = []
    if not directory.exists():
        return result
    for path in sorted(directory.glob('*.json')):
        try:
            data = read(path)
            if data.get('schema') != 'project-handoff-1' or data.get('tipo') != kind:
                raise Invalid('schema_non_valido')
            if check_id(data.get('id')) != path.stem:
                raise Invalid('identita_file_non_valida')
            text(data.get('creato_utc'))
            if datetime.fromisoformat(data['creato_utc']).tzinfo is None:
                raise Invalid('data_senza_fuso')
            if kind == 'ricevuta':
                check_id(data['consegna_id'])
                if not re.fullmatch('[a-f0-9]{64}', data['consegna_sha256']):
                    raise Invalid('impronta_non_valida')
                note_path(root, data['nota'])
            if kind in ('subentro', 'rilascio'):
                check_id(data['incarico_id'])
                if not re.fullmatch('[a-f0-9]{64}', data['incarico_sha256']):
                    raise Invalid('impronta_non_valida')
                text(data['operatore'])
                text(data['precedente_operatore'])
                note_path(root, data['nota'])
            result.append((path, data))
        except (ValueError, OSError, KeyError, TypeError):
            errors.append(path.relative_to(root).as_posix())
    return result


def overlap(left, right):
    if os.name == 'nt':
        left, right = left.casefold(), right.casefold()
    return left == right or left.startswith(right + '/') or right.startswith(left + '/')


def report(root):
    root = Path(root).resolve()
    errors = []
    pending = []
    receipts = records(root, 'ricevute', 'ricevuta', errors)
    releases = records(root, 'rilasci', 'rilascio', errors)
    transfers = records(root, 'subentri', 'subentro', errors)
    claims = []
    for path, data in records(root, '', 'consegna', errors):
        try:
            text(data.get('titolo'))
            text(data.get('sintesi'))
            if not isinstance(data.get('file'), list) or not data['file']:
                raise Invalid('file_richiesti')
            if not isinstance(data.get('prossimi_passi'), list) or not data['prossimi_passi']:
                raise Invalid('passi_richiesti')
            for step in data['prossimi_passi']:
                text(step)
            drift = []
            for item in data['file']:
                p = within(root, item['percorso'])
                if not re.fullmatch('[a-f0-9]{64}', item['sha256']):
                    raise Invalid('impronta_non_valida')
                if not p.is_file() or sha(p) != item['sha256']:
                    drift.append(item['percorso'])
            digest = sha(path)
            matched = False
            for rp, receipt in receipts:
                try:
                    check_id(receipt['consegna_id'])
                    if not re.fullmatch('[a-f0-9]{64}', receipt['consegna_sha256']):
                        raise Invalid('impronta_non_valida')
                    note_path(root, receipt['nota'])
                    if receipt['consegna_id'] == data['id'] and receipt['consegna_sha256'] == digest:
                        matched = True
                except (KeyError, TypeError, ValueError, OSError):
                    if rp.relative_to(root).as_posix() not in errors:
                        errors.append(rp.relative_to(root).as_posix())
            if not matched:
                pending.append({'id': data['id'], 'titolo': data['titolo'], 'percorso': path.relative_to(root).as_posix(), 'sha256': digest, 'file_cambiati': drift, 'origine': data.get('origine')})
        except (KeyError, TypeError, ValueError, OSError):
            errors.append(path.relative_to(root).as_posix())
    for path, data in records(root, 'incarichi', 'incarico', errors):
        try:
            text(data['attivita'])
            text(data['operatore'])
            if not isinstance(data['percorsi'], list) or not data['percorsi']:
                raise Invalid('percorsi_richiesti')
            for rel in data['percorsi']:
                within(root, rel)
            released = False
            data = dict(data, versione_sha256=sha(path))
            remaining = [(p, r) for p, r in releases + transfers if r.get('incarico_id') == data['id']]
            while remaining:
                outgoing = [(p, r) for p, r in remaining if r.get('incarico_sha256') == data['versione_sha256']]
                if len(outgoing) != 1:
                    raise Invalid('transizioni_in_conflitto_o_non_collegate')
                rp, event = outgoing[0]
                if event['precedente_operatore'] != data['operatore']:
                    raise Invalid('operatore_diverso')
                note_path(root, event['nota'])
                remaining.remove((rp, event))
                if event['tipo'] == 'rilascio':
                    if remaining:
                        raise Invalid('transizioni_dopo_rilascio')
                    released = True
                    break
                data['operatore'] = text(event['operatore'])
                data['versione_sha256'] = sha(rp)
            if not released:
                claims.append(data)
        except (KeyError, TypeError, ValueError, OSError):
            errors.append(path.relative_to(root).as_posix())
    conflicts = []
    for i, left in enumerate(claims):
        for right in claims[i + 1:]:
            if any(overlap(a, b) for a in left['percorsi'] for b in right['percorsi']):
                conflicts.append([left['id'], right['id']])
    return {'schema': 'project-handoff-report-1', 'pendenti': pending, 'in_carico': claims,
            'conflitti': conflicts, 'errori': errors}


def opening(root):
    try:
        result = report(root)
    except (ValueError, OSError):
        return ['consegne: registro non verificabile; controllare .claude/memory/consegne'], True
    lines = []
    pending = result['pendenti']
    if pending:
        lines.append('consegne: %d da leggere e riconciliare prima di lavoro dipendente' % len(pending))
        for item in pending[:20]:
            lines.append('  ' + item['percorso'] + ' sha256=' + item['sha256'])
        if len(pending) > 20:
            lines.append('  altre consegne: usare consegne-progetto.py elenca')
    if result['in_carico']:
        lines.append('consegne: %d incarichi aperti; leggere il registro prima di modificare gli stessi percorsi' % len(result['in_carico']))
    if result['errori'] or result['conflitti']:
        lines.append('consegne: registro da verificare, %d errori e %d conflitti' % (len(result['errori']), len(result['conflitti'])))
    return lines, bool(pending or result['errori'] or result['conflitti'])


def origin(root):
    def command(*args):
        result = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=10)
        return result.stdout.strip() if result.returncode == 0 else None
    return {'branch': command('branch', '--show-current'), 'commit': command('rev-parse', 'HEAD')}


def note_path(root, value):
    p = within(root, value)
    if not p.is_file() or not p.read_text(encoding='utf-8-sig').strip():
        raise Invalid('nota_di_riconciliazione_richiesta')
    return {'nota': value, 'nota_sha256': sha(p)}


def run(args):
    root = Path(args.radice).resolve()
    if args.command == 'elenca':
        result = report(root)
        return result, 2 if result['errori'] or result['conflitti'] else 1 if result['pendenti'] else 0
    with locked(root):
        if args.command == 'deposita':
            data = read(Path(args.file))
            record = base_record('consegna')
            record.update({'titolo': text(data.get('titolo')), 'sintesi': text(data.get('sintesi')), 'origine': origin(root)})
            refs = data.get('file')
            steps = data.get('prossimi_passi')
            if not isinstance(refs, list) or not refs or not isinstance(steps, list) or not steps:
                raise Invalid('file_e_prossimi_passi_richiesti')
            record['file'] = [{'percorso': rel, 'sha256': sha(within(root, rel))} for rel in refs]
            record['prossimi_passi'] = [text(s) for s in steps]
            return publish(root, '', record), 0
        if args.command == 'riconcilia':
            item = within(root, STORE + '/' + check_id(args.id) + '.json')
            data = read(item)
            if data.get('tipo') != 'consegna' or data.get('id') != args.id or sha(item) != args.sha256:
                raise Invalid('consegna_cambiata_rileggere')
            record = base_record('ricevuta')
            record.update({'consegna_id': args.id, 'consegna_sha256': args.sha256, **note_path(root, args.nota)})
            return publish(root, 'ricevute', record), 0
        if args.command == 'prendi':
            current = report(root)
            if current['errori'] or current['conflitti']:
                raise Invalid('registro_da_riconciliare')
            for rel in args.percorsi:
                within(root, rel)
            if any(overlap(a, b) for c in current['in_carico'] for a in c['percorsi'] for b in args.percorsi):
                raise Invalid('percorsi_gia_in_carico')
            record = base_record('incarico')
            record.update({'attivita': text(args.attivita), 'operatore': text(args.operatore), 'percorsi': args.percorsi, 'origine': origin(root)})
            return publish(root, 'incarichi', record), 0
        if args.command in ('rilascia', 'subentra'):
            check_id(args.id)
            current = report(root)
            if current['errori'] or current['conflitti']:
                raise Invalid('registro_da_riconciliare')
            claim = next((c for c in current['in_carico'] if c['id'] == args.id), None)
            if claim is None:
                raise Invalid('incarico_aperto_non_trovato')
            if args.command == 'rilascia' and claim['operatore'] != args.operatore:
                raise Invalid('operatore_diverso_richiede_accordo_esplicito')
            record = base_record('rilascio' if args.command == 'rilascia' else 'subentro')
            record.update({'incarico_id': args.id, 'incarico_sha256': claim['versione_sha256'], 'precedente_operatore': claim['operatore'], 'operatore': text(args.operatore), **note_path(root, args.nota)})
            return publish(root, 'rilasci' if args.command == 'rilascia' else 'subentri', record), 0
    raise Invalid('comando_non_valido')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--radice', default='.')
    sub = p.add_subparsers(dest='command', required=True)
    deposit = sub.add_parser('deposita')
    deposit.add_argument('--file', required=True)
    sub.add_parser('elenca')
    ack = sub.add_parser('riconcilia')
    ack.add_argument('--id', required=True)
    ack.add_argument('--sha256', required=True)
    ack.add_argument('--nota', required=True)
    claim = sub.add_parser('prendi')
    claim.add_argument('--attivita', required=True)
    claim.add_argument('--operatore', required=True)
    claim.add_argument('--percorsi', nargs='+', required=True)
    release = sub.add_parser('rilascia')
    release.add_argument('--id', required=True)
    release.add_argument('--operatore', required=True)
    release.add_argument('--nota', required=True)
    transfer = sub.add_parser('subentra')
    transfer.add_argument('--id', required=True)
    transfer.add_argument('--operatore', required=True)
    transfer.add_argument('--nota', required=True)
    try:
        result, code = run(p.parse_args(argv))
    except (Invalid, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result, code = {'status': 'incomplete_requires_review', 'error': str(exc) if isinstance(exc, Invalid) else type(exc).__name__}, 2
    print(json.dumps(result, ensure_ascii=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
