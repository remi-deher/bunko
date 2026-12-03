"""Registre des réglages enregistrés (table `settings`, valeurs en texte) : pour chaque clé, sa valeur par défaut, les
valeurs ou les bornes permises et la conversion texte ↔ valeur typée.

Les réglages de l'interface (`interface=True`) sont renvoyés par `/api/state` et leurs choix sont exportés vers
`frontend/src/lib/contracts.js` (`SETTINGS`) ; ceux du suivi automatique sont lus par `services.follow`."""

from collections.abc import Callable
from dataclasses import dataclass

from bunko.contracts.limits import FOLLOW_INTERVAL_HOURS, FOLLOW_MAX_CHAPTERS, Bounds

DEFAULT_PREVIEW_HEIGHT = 48000

# Visionneuse : disposition des planches, sens de lecture et ajustement (réglages généraux et propres à une série).
READER_LAYOUTS = ('auto', 'single', 'double', 'vertical')
READER_DIRECTIONS = ('ltr', 'rtl')
READER_FITS = ('screen', 'width', 'height', 'real')


def parse_quiet(value: str | None) -> tuple[int, int] | None:
    """« 23-7 » → (23, 7) : heures calmes, début inclus, fin exclue. Toute valeur absente ou invalide donne None."""
    try:
        start, end = (int(x) for x in (value or '').split('-'))
    except ValueError:
        return None
    if not (0 <= start <= 23 and 0 <= end <= 23) or start == end:
        return None
    return start, end


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    default: str | bool | int | float
    kind: type = str  # str, bool, int ou float
    choices: tuple[str, ...] = ()  # valeurs texte permises (vide : libre, voir `check`)
    bounds: Bounds | None = None  # bornes d'un nombre
    check: Callable[[str], bool] | None = None  # règle d'une valeur texte libre
    interface: bool = False  # réglage de l'interface, renvoyé par /api/state

    def parse(self, raw: str):
        """Valeur texte → valeur typée ; ValueError si elle n'est pas permise."""
        if self.kind is bool:
            if raw not in ('0', '1'):
                raise ValueError(raw)
            return raw == '1'
        if self.kind in (int, float):
            value = self.kind(raw)
            if self.bounds and not self.bounds.min <= value <= self.bounds.max:
                raise ValueError(raw)
            return value
        if (self.choices and raw not in self.choices) or (self.check and not self.check(raw)):
            raise ValueError(raw)
        return raw

    def accepts(self, raw: str) -> bool:
        try:
            self.parse(raw)
        except (TypeError, ValueError):
            return False
        return True

    def load(self, raw: str | None):
        """Valeur enregistrée → valeur typée : défaut si absente ou illisible ; un nombre hors bornes y est ramené."""
        if raw is None:
            return self.default
        if self.kind is bool:
            return raw != '0'  # seul « 0 » désactive (valeurs historiques)
        if self.kind in (int, float):
            try:
                value = self.kind(raw)
            except ValueError:
                return self.default
            return min(max(value, self.kind(self.bounds.min)), self.kind(self.bounds.max)) if self.bounds else value
        return raw if self.accepts(raw) else self.default

    def dump(self, value) -> str:
        """Valeur typée → texte enregistré."""
        if self.kind is bool:
            return '1' if value else '0'
        if self.kind is float:
            return f'{value:g}'
        return str(value)


REGISTRY: dict[str, Setting] = {
    s.key: s
    for s in (
        Setting('theme', 'auto', choices=('auto', 'light', 'dark'), interface=True),
        Setting('sort', 'recent', choices=('recent', 'az', 'unread', 'chapters'), interface=True),
        # « mode » : ancien réglage unique, relu tant que « layout » n'est pas choisi.
        Setting('mode', 'scroll', choices=('scroll', 'page', 'page-rtl', 'double', 'double-rtl'), interface=True),
        # Valeur vide : rien de choisi, la visionneuse décide d'après le livre.
        Setting('layout', '', choices=('', *READER_LAYOUTS), interface=True),
        Setting('direction', '', choices=('', *READER_DIRECTIONS), interface=True),
        Setting('fit', 'screen', choices=READER_FITS, interface=True),
        Setting('cover', 'on', choices=('on', 'off'), interface=True),  # double page : la couverture reste seule
        Setting('autohide', 'off', choices=('on', 'off'), interface=True),  # barres de la visionneuse masquées seules
        Setting('view', 'grid', choices=('grid', 'list', 'compact'), interface=True),
        # « all » ou l'identifiant d'une bibliothèque existante : l'identifiant est vérifié par `services.state`.
        Setting('library', 'all', choices=('all',), interface=True),
        Setting(
            'preview_height',
            str(DEFAULT_PREVIEW_HEIGHT),
            choices=('4800', '9600', '24000', '48000', '96000', '128000'),
            interface=True,
        ),
        Setting(
            'disabled_sources',
            '',
            check=lambda v: len(v) <= 4096 and all(c.isascii() and (c.isalnum() or c in '-_,') for c in v),
            interface=True,
        ),
        Setting('follow_enabled', True, kind=bool),
        Setting('follow_interval', float(FOLLOW_INTERVAL_HOURS.default), kind=float, bounds=FOLLOW_INTERVAL_HOURS),
        Setting('follow_quiet', '', check=lambda v: v == '' or parse_quiet(v) is not None),
        Setting('follow_max_chapters', FOLLOW_MAX_CHAPTERS.default, kind=int, bounds=FOLLOW_MAX_CHAPTERS),
    )
}

# Réglages de l'interface et leurs valeurs permises (exportés vers l'interface).
ALLOWED_SETTINGS: dict[str, tuple[str, ...]] = {k: s.choices for k, s in REGISTRY.items() if s.interface}
