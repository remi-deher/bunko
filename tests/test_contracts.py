"""Tests des contrats Pydantic, des StrEnum métier, de la traduction des erreurs et du schéma OpenAPI."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.api.app import create_app, status_for_error
from bunko.contracts import (
    ACTIVE_JOB_STATUSES,
    CHAPTER_STATE_RANK,
    RETRYABLE_JOB_STATUSES,
    ChapterState,
    Format,
    Grouping,
    JobProgressOut,
    JobStatus,
    Lecture,
    ReadKind,
    RefreshPhase,
    RefreshStatus,
    SeriesSummaryOut,
)
from bunko.errors import (
    ConflictError,
    CooldownError,
    CorruptedDataError,
    InvalidInputError,
    NotFoundError,
    ResourceTooLargeError,
    SourceTimeoutError,
    SourceUnavailableError,
    UnsupportedCapabilityError,
)


class ContractsAndEnums(unittest.TestCase):
    def test_strenum_values_match_storage_and_frontend(self):
        self.assertEqual(
            [s.value for s in JobStatus],
            ['en attente', 'en cours', 'terminé', 'interrompu', 'annulé', 'erreur'],
        )
        self.assertEqual(ACTIVE_JOB_STATUSES, (JobStatus.PENDING, JobStatus.RUNNING))
        self.assertEqual(RETRYABLE_JOB_STATUSES, (JobStatus.INTERRUPTED, JobStatus.CANCELLED, JobStatus.ERROR))
        self.assertEqual(
            list(CHAPTER_STATE_RANK),
            [
                ChapterState.DOWNLOADED,
                ChapterState.RUNNING,
                ChapterState.PENDING,
                ChapterState.UNCERTAIN,
                ChapterState.ERROR,
                ChapterState.INTERRUPTED,
                ChapterState.NONE,
            ],
        )
        self.assertEqual([s.value for s in RefreshStatus], ['running', 'done', 'error', 'cancelled'])
        self.assertEqual([p.value for p in RefreshPhase], ['open', 'loading', 'challenge', 'pages', 'finish'])
        self.assertEqual(
            (Format.BOTH, Lecture.MANGA, Grouping.BATCHES, ReadKind.PREVIEW), ('les-deux', 'manga', 'lots', 'preview')
        )

    def test_domain_errors_map_to_http_status_without_transport_coupling(self):
        cases = (
            (InvalidInputError('invalide'), 400),
            (NotFoundError('absent'), 404),
            (ConflictError('conflit'), 409),
            (ResourceTooLargeError('trop lourd'), 413),
            (CooldownError('patientez', retry_after=30), 429),
            (CorruptedDataError('cbz cassé'), 500),
            (UnsupportedCapabilityError('pas d’aperçu'), 501),
            (SourceUnavailableError('ko'), 502),
            (SourceTimeoutError('trop long'), 504),
        )
        for exc, expected in cases:
            self.assertEqual(status_for_error(exc), expected)
            self.assertTrue(exc.detail)

    def test_conditional_serializers(self):
        base = {
            'url': 'https://mangas-origines.fr/oeuvre/a/',
            'slug': 'a',
            'title': 'A',
            'chapters': ['1'],
            'updated': 1.0,
            'source': 'Mangas Origines',
            'book_count': 0,
            'book_size': 0,
        }
        ungrouped = SeriesSummaryOut(**base).model_dump()
        self.assertIsNone(ungrouped['group_id'])
        self.assertNotIn('group_title', ungrouped)
        self.assertNotIn('group_preferred', ungrouped)

        grouped = SeriesSummaryOut(**base, group_id=3, group_title='Grp', group_preferred=base['url']).model_dump()
        self.assertEqual(grouped['group_title'], 'Grp')
        self.assertEqual(grouped['group_preferred'], base['url'])

        self.assertEqual(JobProgressOut().model_dump(), {})
        self.assertEqual(
            JobProgressOut(chapter='2', started=1, image=3, images=10).model_dump(),
            {'chapter': '2', 'started': 1, 'image': 3, 'images': 10},
        )

    def test_openapi_reports_package_version(self):
        from bunko import __version__

        self.assertEqual(create_app().openapi()['info']['version'], __version__)
        self.assertRegex(__version__, r'^\d+\.\d+\.\d+$')

    def test_openapi_exposes_typed_contracts_for_all_json_routes(self):
        schema = create_app().openapi()
        components = schema['components']['schemas']
        for expected_model in (
            'ErrorOut',
            'SeriesSummaryOut',
            'SeriesDetailOut',
            'GroupDetailOut',
            'JobOut',
            'RefreshOut',
            'ReaderInfoOut',
            'StateOut',
            'SourceInfoOut',
            'SourceSearchOut',
        ):
            self.assertIn(expected_model, components)

        non_json_routes = {
            ('/api/events', 'get'),
            ('/api/books/download', 'get'),
            ('/api/covers/{name}', 'get'),
            ('/api/cover/{key}', 'get'),
            ('/api/reader/page', 'get'),
        }
        for path, methods in schema['paths'].items():
            for method, spec in methods.items():
                if (path, method) in non_json_routes:
                    continue
                ok_schema = spec['responses']['200']['content']['application/json']['schema']
                self.assertNotEqual(ok_schema, {}, f'Schéma de sortie manquant sur {method.upper()} {path}')


class FrontendContracts(unittest.TestCase):
    """`frontend/src/lib/contracts.js` est généré depuis `bunko.contracts` : l'interface n'en recopie aucune valeur."""

    def test_generated_file_is_up_to_date(self):
        from bunko.contracts import export

        self.assertEqual(export.main(['--check']), 0, 'lancez « python -m bunko.contracts.export »')

    def test_every_business_enum_is_exported(self):
        from enum import StrEnum

        from bunko.contracts import enums, export

        declared = {v for v in vars(enums).values() if isinstance(v, type) and issubclass(v, StrEnum) and v is not StrEnum}
        self.assertEqual(declared, set(export.ENUMS))

    def test_request_bounds_come_from_the_shared_limits(self):
        from bunko.contracts import FollowSettingsIn, PrefsIn
        from bunko.contracts.limits import BATCH_SIZE, FOLLOW_INTERVAL_HOURS, FOLLOW_MAX_CHAPTERS

        def bounds(model, name):
            meta = model.model_fields[name].metadata
            return next(m.ge for m in meta if hasattr(m, 'ge')), next(m.le for m in meta if hasattr(m, 'le'))

        self.assertEqual(bounds(PrefsIn, 'size'), (BATCH_SIZE.min, BATCH_SIZE.max))
        self.assertEqual(PrefsIn.model_fields['size'].default, BATCH_SIZE.default)
        self.assertEqual(bounds(FollowSettingsIn, 'interval_hours'), (FOLLOW_INTERVAL_HOURS.min, FOLLOW_INTERVAL_HOURS.max))
        self.assertEqual(bounds(FollowSettingsIn, 'max_chapters'), (FOLLOW_MAX_CHAPTERS.min, FOLLOW_MAX_CHAPTERS.max))


if __name__ == '__main__':
    unittest.main()
