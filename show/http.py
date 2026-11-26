import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
from pathlib import Path
import sqlite3
from urllib.parse import unquote

from catalog.cues import CueConflict, create_cue_tables
from catalog.programs import UnknownProgram, create_program_tables
from catalog.seed import initialize_catalog
from catalog.translations import (
    TranslationConflict, create_translation_tables, register_cue_with_translations,
)
from bilingual.issue import BilingualPlanBlocked, build_bilingual_snapshot
from bilingual.repository import create_bilingual_tables, insert_bilingual_release
from close.excerpts import create_excerpt_tables
from close.finalize import CloseIncomplete, finish_show
from close.lookup import UnknownExcerpt, read_excerpt
from draft.revisions import UnknownDraft, create_draft_tables, save_draft
from inputs import InvalidInput, require_key, require_object, require_record_id
from release.issue import PublicationBlocked, issue_release
from release.lookup import UnknownRelease, read_release
from release.repository import create_release_tables
from show.advance import AdvanceConflict, advance_show
from show.display_log import create_display_tables
from show.receipts import create_receipt_tables
from show.session import UnknownShow, create_show_tables, open_show
from timing.layout import preview_draft


_LOG = logging.getLogger(__name__)
_MAX_BODY_BYTES = 1024 * 1024


class UnknownRoute(LookupError):
    pass


def _connect(database):
    db = sqlite3.connect(database, timeout=5, isolation_level=None)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_database(database, seed=None):
    with closing(_connect(database)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        create_program_tables(db)
        create_cue_tables(db)
        create_translation_tables(db)
        create_draft_tables(db)
        create_release_tables(db)
        create_show_tables(db)
        create_display_tables(db)
        create_receipt_tables(db)
        create_excerpt_tables(db)
        create_bilingual_tables(db)
        if seed is not None:
            initialize_catalog(db, seed)


def _path_id(segment):
    if not (segment.isascii() and segment.isdecimal() and len(segment) <= 19):
        raise UnknownRoute('Unknown resource')
    try:
        return require_record_id(int(segment), 'resource')
    except InvalidInput as exc:
        raise UnknownRoute('Unknown resource') from exc


def _route(db, method, parts, data):
    match method, parts:
        case 'POST', ['programs', program, 'cues']:
            return 201, register_cue_with_translations(db, program, data)
        case 'POST', ['programs', program, 'drafts']:
            return 201, save_draft(db, program, data).summary()
        case 'GET', ['drafts', draft, 'preview']:
            return 200, preview_draft(db, _path_id(draft)).as_dict()
        case 'POST', ['releases']:
            draft = require_record_id(data.get('draft'), 'draft')
            return 201, issue_release(db, draft).as_dict()
        case 'POST', ['drafts', draft, 'bilingual-releases']:
            draft_number = _path_id(draft)
            snapshot = build_bilingual_snapshot(db, draft_number, data)
            return 201, insert_bilingual_release(db, snapshot).as_dict()
        case 'GET', ['releases', release]:
            return 200, read_release(db, _path_id(release)).as_dict()
        case 'POST', ['shows']:
            release = require_record_id(data.get('release'), 'release')
            return 201, open_show(db, release)
        case 'POST', ['shows', show, 'advance']:
            request = require_key(data.get('request'), 'request')
            expected = require_key(data.get('expected'), 'expected')
            return 200, advance_show(db, _path_id(show), request, expected)
        case 'POST', ['shows', show, 'finish']:
            result = finish_show(db, _path_id(show))
            return 200, {'show': result.show, 'excerpt': result.excerpt}
        case 'GET', ['excerpts', excerpt]:
            return 200, read_excerpt(db, _path_id(excerpt)).as_dict()
        case _:
            raise UnknownRoute('Unknown route')


def _error(status, code, message, **details):
    return status, {'error': code, 'message': str(message), **details}


_HTTP_ERRORS = {
    UnknownRoute: (404, 'not_found'),
    UnknownProgram: (404, 'unknown_program'),
    UnknownDraft: (404, 'unknown_draft'),
    UnknownRelease: (404, 'unknown_release'),
    UnknownShow: (404, 'unknown_show'),
    UnknownExcerpt: (404, 'unknown_excerpt'),
    InvalidInput: (422, 'invalid_input'),
    CueConflict: (409, 'cue_conflict'),
    TranslationConflict: (409, 'translation_conflict'),
    CloseIncomplete: (409, 'show_incomplete'),
}


def dispatch_request(database, method, path, body=None):
    try:
        raw_path = path.partition('?')[0]
        if not raw_path.startswith('/'):
            raise UnknownRoute('Unknown route')
        parts = [unquote(part, errors='strict') for part in raw_path[1:].split('/')]
        data = require_object(body, 'request') if method == 'POST' else None
        with closing(_connect(database)) as db, db:
            db.execute('BEGIN IMMEDIATE' if method == 'POST' else 'BEGIN')
            return _route(db, method, parts, data)
    except AdvanceConflict as exc:
        return _error(409, exc.code, exc, **exc.details)
    except BilingualPlanBlocked as exc:
        payload = exc.as_dict()
        return 409, payload
    except PublicationBlocked as exc:
        return _error(409, 'publication_blocked', exc, preview=exc.trial.as_dict())
    except tuple(_HTTP_ERRORS) as exc:
        status, code = _HTTP_ERRORS[type(exc)]
        return _error(status, code, exc)
    except UnicodeDecodeError:
        return _error(400, 'invalid_path', 'Path must be valid UTF-8')
    except sqlite3.OperationalError as exc:
        code = getattr(exc, 'sqlite_errorcode', 0) & 255
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return _error(503, 'database_busy', 'Database is busy')
        raise


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('JSON float is outside the finite range')
    return number


def _invalid_constant(value):
    raise ValueError(f'Invalid JSON value {value}')


def _decode_json(raw):
    return json.loads(raw.decode('utf-8'), parse_constant=_invalid_constant, parse_float=_finite_float)


def serve(database, port=0, *, seed=None):
    """Initialize storage and return a bound loopback server to the caller."""
    initialize_database(database, seed)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            _LOG.debug(format, *args)

        def _send_json(self, status, payload):
            encoded = json.dumps(payload, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            try:
                self.wfile.write(encoded)
            except (BrokenPipeError, ConnectionResetError):
                _LOG.debug('HTTP peer disconnected before receiving its response')

        def _dispatch(self, body=None):
            try:
                response = dispatch_request(database, self.command, self.path, body)
            except Exception:
                _LOG.exception('Request processing failed')
                response = _error(500, 'internal_error', 'Request processing failed')
            self._send_json(*response)

        def do_GET(self):
            self._dispatch()

        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length < 0:
                    raise ValueError('Negative content length')
                if length > _MAX_BODY_BYTES:
                    self._send_json(*_error(413, 'body_too_large', 'JSON body exceeds 1 MiB'))
                    return
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError('Incomplete JSON body')
                body = _decode_json(raw) if raw else {}
            except (UnicodeError, ValueError):
                self._send_json(*_error(400, 'invalid_json', 'Expected a UTF-8 JSON body'))
                return
            self._dispatch(body)

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Touring exhibition caption service')
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init')
    init.add_argument('--db', type=Path, required=True)
    init.add_argument('--seed', type=Path, required=True)
    service = commands.add_parser('serve')
    service.add_argument('--db', type=Path, required=True)
    service.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)
    if args.command == 'init':
        seed = require_object(_decode_json(args.seed.read_bytes()), 'seed')
        initialize_database(args.db, seed)
        return 0
    with serve(args.db, args.port) as server:
        host, port = server.server_address
        print(json.dumps({'host': host, 'port': port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
