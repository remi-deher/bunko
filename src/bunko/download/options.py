"""Options d'un téléchargement : une seule description, de la tâche (`services.jobs`) au moteur (`download.engine`), en
passant par la ligne de commande du téléchargeur lancé en sous-processus (`to_argv` / `from_cli`)."""

from dataclasses import dataclass

from bunko.contracts.enums import Format, Grouping, Lecture
from bunko.contracts.limits import BATCH_SIZE

DEFAULT_PAUSE = 0.5  # secondes entre deux requêtes réussies


@dataclass(frozen=True, slots=True)
class DownloadOptions:
    format: Format = Format.BOTH
    lecture: Lecture = Lecture.WEBTOON
    grouping: Grouping = Grouping.CHAPTER
    batch_size: int | None = None  # chapitres par livre, seulement avec le regroupement « lots »
    pause: float = DEFAULT_PAUSE
    replace: bool = False  # recréer les livres existants
    ignore_error: bool = False  # créer un livre incomplet plutôt que d'échouer sur une image

    def __post_init__(self):
        """Convertit les valeurs texte (ligne de commande, base) en énumérations ; ValueError si une option est invalide."""
        object.__setattr__(self, 'format', Format(self.format))
        object.__setattr__(self, 'lecture', Lecture(self.lecture))
        object.__setattr__(self, 'grouping', Grouping(self.grouping))
        if self.grouping == Grouping.BATCHES:
            if self.batch_size is None or not BATCH_SIZE.min <= self.batch_size <= BATCH_SIZE.max:
                raise ValueError(f'--regroupement lots nécessite --taille-lot entre {BATCH_SIZE.min} et {BATCH_SIZE.max}')
        elif self.batch_size is not None:
            raise ValueError('--taille-lot nécessite --regroupement lots')
        if self.pause < 0:
            raise ValueError('la pause doit être positive ou nulle')

    @property
    def formats(self) -> tuple[Format, ...]:
        """Formats de livre à créer, dans l'ordre d'écriture."""
        return (Format.CBZ, Format.PDF) if self.format == Format.BOTH else (self.format,)

    def to_argv(self) -> list[str]:
        """Arguments de `python -m bunko.download` qui reproduisent ces options (les valeurs par défaut sont omises)."""
        argv = ['--format', str(self.format), '--lecture', str(self.lecture), '--regroupement', str(self.grouping)]
        if self.batch_size is not None:
            argv += ['--taille-lot', str(self.batch_size)]
        if self.pause != DEFAULT_PAUSE:
            argv += ['--pause', f'{self.pause:g}']
        if self.replace:
            argv.append('--remplacer')
        if self.ignore_error:
            argv.append('--ignore-error')
        return argv

    @classmethod
    def from_cli(cls, args) -> 'DownloadOptions':
        """Options lues par `argparse` (`download.cli`) ; ValueError si elles sont incohérentes."""
        return cls(
            format=args.format,
            lecture=args.lecture,
            grouping=args.regroupement,
            batch_size=args.taille_lot,
            pause=args.pause,
            replace=args.remplacer,
            ignore_error=args.ignore_error,
        )
