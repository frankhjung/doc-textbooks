#!/usr/bin/env python3
"""Build flattened textbook static assets and generate the searchable index."""

import argparse
import re
import shutil
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import assert_never, override
from urllib.parse import quote

from jinja2 import Environment
from PIL import Image, ImageOps

EXCLUDED_DIRS: frozenset[str] = frozenset(
    {"docs", "public", "scripts", "templates", "tests"}
)
RESERVED_FILENAMES: frozenset[str] = frozenset({"index.html", "public.css"})
JPEG_SUFFIXES: frozenset[str] = frozenset({".jpeg", ".jpg"})
THUMBNAIL_MAX_WIDTH: int = 320
THUMBNAIL_QUALITY: int = 82
DEFAULT_SITE_TITLE: str = "Textbook Index"
DEFAULT_CSS_HREF: str = "public.css"
DEFAULT_EMPTY_MESSAGE: str = "No HTML textbooks were found."
IGNORED_TITLE_ANCESTORS: frozenset[str] = frozenset(
    {"svg", "math", "script", "style", "noscript", "template"}
)
VOID_ELEMENTS: frozenset[str] = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_SLUG_SPLIT_RE: re.Pattern[str] = re.compile(r"[-_\s]+")


@dataclass(frozen=True, slots=True)
class Ok[T]:
    """Success variant of a domain result."""

    value: T


@dataclass(frozen=True, slots=True)
class Err[E]:
    """Failure variant of a domain result."""

    error: E


type Result[T, E] = Ok[T] | Err[E]


@dataclass(frozen=True, slots=True)
class DuplicateFilenameError:
    """Validation failure raised when flattened output filenames collide."""

    normalized_name: str
    paths: tuple[Path, ...]


@dataclass(frozen=True, slots=True)
class ReservedFilenameError:
    """Validation failure raised when a textbook uses a reserved filename."""

    filename: str
    source_path: Path


@dataclass(frozen=True, slots=True)
class EmptyLibraryError:
    """Validation failure raised when no HTML textbooks are discovered."""

    root_dir: Path


type ValidationError = (
    DuplicateFilenameError | ReservedFilenameError | EmptyLibraryError
)


@dataclass(frozen=True, slots=True)
class DiscoveredBook:
    """Raw textbook edition and optional companion thumbnail found on disk."""

    html_path: Path
    title: str
    thumbnail_path: Path | None = None


@dataclass(frozen=True, slots=True)
class TextbookSource:
    """Validated HTML textbook source mapped to its flattened targets."""

    source_path: Path
    target_name: str
    title: str
    thumbnail_path: Path | None = None
    thumbnail_name: str | None = None


@dataclass(frozen=True, slots=True)
class IndexEntry:
    """Renderable textbook entry for the index template."""

    title: str
    href: str
    search_text: str
    thumbnail_href: str | None = None


@dataclass(frozen=True, slots=True)
class SitePlan:
    """Immutable build plan containing validated textbooks and index entries."""

    books: tuple[TextbookSource, ...]
    entries: tuple[IndexEntry, ...]


@dataclass(frozen=True, slots=True)
class BuildConfig:
    """CLI configuration for building the flattened textbook site."""

    root_dir: Path
    output_dir: Path
    template_path: Path
    style_path: Path
    css_href: str
    site_title: str
    allow_empty: bool


class _TitleParser(HTMLParser):
    """Extract text from the first document-level HTML title element."""

    def __init__(self) -> None:
        """Initialise parser state with decoded character references."""
        super().__init__(convert_charrefs=True)
        self._stack: list[str] = []
        self._capturing: bool = False
        self._done: bool = False
        self._chunks: list[str] = []

    @property
    def title(self) -> str:
        """Return captured title text with collapsed whitespace."""
        return " ".join("".join(self._chunks).split())

    @override
    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        """Begin capturing when entering the first document title tag."""
        del attrs
        tag_lower = tag.casefold()
        if (
            tag_lower == "title"
            and not self._done
            and not any(anc in IGNORED_TITLE_ANCESTORS for anc in self._stack)
        ):
            self._capturing = True
        if tag_lower not in VOID_ELEMENTS:
            self._stack.append(tag_lower)

    @override
    def handle_endtag(self, tag: str) -> None:
        """Stop capturing when leaving an active title element."""
        tag_lower = tag.casefold()
        if tag_lower == "title" and self._capturing:
            self._capturing = False
            self._done = True
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index] == tag_lower:
                del self._stack[index:]
                break

    @override
    def handle_data(self, data: str) -> None:
        """Accumulate character data while inside the target title element."""
        if self._capturing:
            self._chunks.append(data)


def parse_html_title(raw_html: str, *, fallback: str) -> str:
    """Parse the HTML document title, returning fallback when blank."""
    parser = _TitleParser()
    parser.feed(raw_html)
    parser.close()
    return parser.title or fallback


def is_candidate_book_dir(
    dir_name: str,
    *,
    excluded_dirs: frozenset[str] = EXCLUDED_DIRS,
) -> bool:
    """Return whether a top-level directory name is a textbook candidate."""
    if not dir_name or dir_name.startswith((".", "_")):
        return False
    excluded_casefolded = {name.casefold() for name in excluded_dirs}
    return dir_name.casefold() not in excluded_casefolded


def _normalize_slug(stem: str) -> str:
    """Normalise separators and case for stem-to-thumbnail matching."""
    return _SLUG_SPLIT_RE.sub("-", stem.strip()).casefold()


def select_thumbnail(
    html_path: Path,
    jpeg_files: Sequence[Path],
) -> Path | None:
    """Choose the best matching JPEG thumbnail for a textbook HTML file."""
    if not jpeg_files:
        return None
    if len(jpeg_files) == 1:
        return jpeg_files[0]

    ordered = sorted(jpeg_files, key=lambda path: path.name.casefold())
    exact_stem = html_path.stem.casefold()
    if match := next((p for p in ordered if p.stem.casefold() == exact_stem), None):
        return match

    normalized_stem = _normalize_slug(html_path.stem)
    if match := next(
        (p for p in ordered if _normalize_slug(p.stem) == normalized_stem),
        None,
    ):
        return match

    dir_slug = _normalize_slug(html_path.parent.name)
    if match := next(
        (p for p in ordered if _normalize_slug(p.stem) == dir_slug),
        None,
    ):
        return match

    return None


def plan_site(
    candidates: Sequence[DiscoveredBook],
    *,
    root_dir: Path,
    reserved_names: frozenset[str] = RESERVED_FILENAMES,
    allow_empty: bool = False,
) -> Result[SitePlan, ValidationError]:
    """Validate discovered textbooks and build an immutable site plan."""
    reserved_casefolded = {name.casefold() for name in reserved_names}
    grouped: dict[str, set[Path]] = defaultdict(set)

    for candidate in candidates:
        asset_paths = [candidate.html_path]
        if candidate.thumbnail_path is not None:
            asset_paths.append(candidate.thumbnail_path)
        for asset_path in asset_paths:
            normalized = asset_path.name.casefold()
            if normalized in reserved_casefolded:
                return Err(
                    ReservedFilenameError(
                        filename=asset_path.name,
                        source_path=asset_path,
                    )
                )
            grouped[normalized].add(asset_path)

    for normalized_name, paths in sorted(grouped.items()):
        if len(paths) > 1:
            return Err(
                DuplicateFilenameError(
                    normalized_name=normalized_name,
                    paths=tuple(sorted(paths)),
                )
            )

    if not candidates and not allow_empty:
        return Err(EmptyLibraryError(root_dir=root_dir))

    books = tuple(
        sorted(
            (
                TextbookSource(
                    source_path=candidate.html_path,
                    target_name=candidate.html_path.name,
                    title=candidate.title,
                    thumbnail_path=candidate.thumbnail_path,
                    thumbnail_name=(
                        candidate.thumbnail_path.name
                        if candidate.thumbnail_path is not None
                        else None
                    ),
                )
                for candidate in candidates
            ),
            key=lambda book: book.target_name.casefold(),
        )
    )
    entries = tuple(
        sorted(
            (
                IndexEntry(
                    title=book.title,
                    href=quote(book.target_name),
                    search_text=book.title.lower(),
                    thumbnail_href=(
                        quote(book.thumbnail_name)
                        if book.thumbnail_name is not None
                        else None
                    ),
                )
                for book in books
            ),
            key=lambda entry: (entry.title.casefold(), entry.href.casefold()),
        )
    )
    return Ok(SitePlan(books=books, entries=entries))


def render_index_html(
    template_text: str,
    *,
    site_title: str,
    css_href: str,
    entries: Sequence[IndexEntry],
    empty_message: str = DEFAULT_EMPTY_MESSAGE,
) -> str:
    """Render the index HTML document from template source and entries."""
    environment = Environment(
        autoescape=True,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = environment.from_string(template_text)
    rendered = template.render(
        site_title=site_title,
        css_href=css_href,
        entries=entries,
        empty_message=empty_message,
    )
    return rendered if rendered.endswith("\n") else f"{rendered}\n"


def format_validation_error(error: ValidationError) -> str:
    """Format a structured validation failure for stderr reporting."""
    match error:
        case DuplicateFilenameError(normalized_name=name, paths=paths):
            details = "\n".join(f"  - {path}" for path in paths)
            return (
                "Error: duplicate filename detected for flattened "
                f"output ({name}):\n{details}"
            )
        case ReservedFilenameError(filename=name, source_path=path):
            return (
                "Error: textbook filename collides with reserved site "
                f"asset '{name}': {path}"
            )
        case EmptyLibraryError(root_dir=root_dir):
            return f"Error: no HTML textbooks found under {root_dir}"
        case _:
            assert_never(error)


def read_html_title(html_path: Path) -> str:
    """Read an HTML file from disk and extract its document title."""
    raw_html = html_path.read_text(encoding="utf-8", errors="replace")
    return parse_html_title(raw_html, fallback=html_path.stem)


def discover_books(root_dir: Path) -> tuple[DiscoveredBook, ...]:
    """Discover HTML textbooks and JPEG thumbnails in candidate directories."""
    book_dirs = sorted(
        (
            entry
            for entry in root_dir.iterdir()
            if entry.is_dir()
            and not entry.is_symlink()
            and is_candidate_book_dir(entry.name)
        ),
        key=lambda entry: entry.name.casefold(),
    )
    discovered: list[DiscoveredBook] = []
    for book_dir in book_dirs:
        children = sorted(
            (
                item
                for item in book_dir.iterdir()
                if item.is_file()
                and not item.is_symlink()
                and not item.name.startswith(".")
            ),
            key=lambda item: item.name.casefold(),
        )
        html_files = [item for item in children if item.suffix.casefold() == ".html"]
        jpeg_files = [
            item for item in children if item.suffix.casefold() in JPEG_SUFFIXES
        ]
        for html_file in html_files:
            discovered.append(
                DiscoveredBook(
                    html_path=html_file,
                    title=read_html_title(html_file),
                    thumbnail_path=select_thumbnail(html_file, jpeg_files),
                )
            )
    return tuple(discovered)


def write_thumbnail(
    source_path: Path,
    dest_path: Path,
    *,
    max_width: int = THUMBNAIL_MAX_WIDTH,
    quality: int = THUMBNAIL_QUALITY,
) -> None:
    """Resize and re-encode a JPEG cover thumbnail for the index page."""
    with Image.open(source_path) as raw_image:
        transposed = ImageOps.exif_transpose(raw_image)
        image = transposed.convert("RGB") if transposed.mode != "RGB" else transposed
        if image.width > max_width:
            image.thumbnail(
                (max_width, image.height),
                resample=Image.Resampling.LANCZOS,
            )
        image.save(dest_path, format="JPEG", quality=quality, optimize=True)


def write_site(plan: SitePlan, config: BuildConfig) -> None:
    """Materialise flattened HTML, JPEG thumbnails, CSS, and index page."""
    config.output_dir.mkdir(parents=True, exist_ok=True)
    copied_thumbnails: set[Path] = set()
    for book in plan.books:
        shutil.copy2(book.source_path, config.output_dir / book.target_name)
        if (
            book.thumbnail_path is not None
            and book.thumbnail_name is not None
            and book.thumbnail_path not in copied_thumbnails
        ):
            write_thumbnail(
                book.thumbnail_path,
                config.output_dir / book.thumbnail_name,
            )
            copied_thumbnails.add(book.thumbnail_path)
    shutil.copy2(config.style_path, config.output_dir / "public.css")
    template_text = config.template_path.read_text(encoding="utf-8")
    index_html = render_index_html(
        template_text,
        site_title=config.site_title,
        css_href=config.css_href,
        entries=plan.entries,
    )
    (config.output_dir / "index.html").write_text(index_html, encoding="utf-8")


class _CliNamespace(argparse.Namespace):
    """Typed CLI argument container for strict static type checking."""

    root_dir: Path
    output_dir: Path
    template: Path
    style: Path
    css_href: str
    site_title: str
    allow_empty: bool


def parse_args(argv: Sequence[str] | None = None) -> BuildConfig:
    """Parse command-line options into an immutable BuildConfig."""
    parser = argparse.ArgumentParser(
        description="Flatten HTML textbooks and generate a searchable index page."
    )
    parser.add_argument("--root-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--style", required=True, type=Path)
    parser.add_argument("--css-href", default=DEFAULT_CSS_HREF)
    parser.add_argument("--site-title", default=DEFAULT_SITE_TITLE)
    parser.add_argument("--allow-empty", action="store_true")
    namespace = parser.parse_args(argv, namespace=_CliNamespace())
    return BuildConfig(
        root_dir=namespace.root_dir,
        output_dir=namespace.output_dir,
        template_path=namespace.template,
        style_path=namespace.style,
        css_href=namespace.css_href,
        site_title=namespace.site_title,
        allow_empty=namespace.allow_empty,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run validation, flattening, and index generation from CLI arguments."""
    config = parse_args(argv)
    if not config.root_dir.is_dir():
        print(
            f"Error: root directory does not exist: {config.root_dir}",
            file=sys.stderr,
        )
        return 1
    if not config.template_path.is_file():
        print(
            f"Error: template file does not exist: {config.template_path}",
            file=sys.stderr,
        )
        return 1
    if not config.style_path.is_file():
        print(
            f"Error: stylesheet file does not exist: {config.style_path}",
            file=sys.stderr,
        )
        return 1

    candidates = discover_books(config.root_dir)
    result = plan_site(
        candidates,
        root_dir=config.root_dir,
        allow_empty=config.allow_empty,
    )
    match result:
        case Ok(value=plan):
            write_site(plan, config)
            return 0
        case Err(error=validation_error):
            print(format_validation_error(validation_error), file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
