"""Unit and property-based tests for the textbook static site builder."""

import html
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from PIL import Image
from scripts.build_site import (
    DiscoveredBook,
    DuplicateFilenameError,
    EmptyLibraryError,
    Err,
    IndexEntry,
    Ok,
    ReservedFilenameError,
    is_candidate_book_dir,
    main,
    parse_html_title,
    plan_site,
    render_index_html,
    select_thumbnail,
)

SAFE_STEM_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
SAFE_STEMS = st.text(alphabet=SAFE_STEM_ALPHABET, min_size=1, max_size=24).filter(
    lambda value: value.casefold() != "index"
)
NON_BLANK_TEXT = st.text(
    alphabet=st.characters(
        blacklist_categories=("Cs", "Cc"),
        min_codepoint=32,
        max_codepoint=126,
    ),
    min_size=1,
    max_size=60,
).filter(lambda value: bool(value.strip()))


def test_parse_html_title_decodes_entities_and_normalizes_whitespace() -> None:
    """Verify entity decoding and whitespace collapsing inside title tags."""
    raw = "<html><head><title>\n  Type   &amp;\tEffects \n</title></head></html>"
    assert parse_html_title(raw, fallback="book") == "Type & Effects"


def test_parse_html_title_ignores_comments_and_svg_titles() -> None:
    """Ignore title elements nested inside HTML comments or SVG fragments."""
    raw = (
        "<html><head>"
        "<!-- <title>Comment Title</title> -->"
        "</head><body>"
        "<svg><title>Diagram Title</title></svg>"
        "<title>Real   Textbook</title>"
        "</body></html>"
    )
    assert parse_html_title(raw, fallback="book") == "Real Textbook"


def test_parse_html_title_falls_back_when_missing_or_blank() -> None:
    """Fall back to the file stem when no non-empty title element exists."""
    assert parse_html_title("<html><head></head></html>", fallback="stem") == "stem"
    assert (
        parse_html_title("<html><head><title>   </title></head></html>", fallback="s")
        == "s"
    )


def test_is_candidate_book_dir_excludes_infra_and_hidden_directories() -> None:
    """Exclude hidden, underscore, and infrastructure directory names."""
    excluded = (
        ".git",
        ".github",
        ".venv",
        "__pycache__",
        "docs",
        "public",
        "scripts",
        "templates",
        "tests",
    )
    for name in excluded:
        assert not is_candidate_book_dir(name)
    assert is_candidate_book_dir("dynamic-programming-in-haskell")
    assert is_candidate_book_dir("type-level-programming-in-haskell")


def test_select_thumbnail_handles_empty_single_and_multiple_jpegs() -> None:
    """Resolve zero, single, and multi-JPEG candidates deterministically."""
    book_dir = Path("/books/dynamic-programming-in-haskell")
    html_path = book_dir / "Dynamic_Programming_in_Haskell.html"

    assert select_thumbnail(html_path, []) is None

    sole_jpeg = book_dir / "dynamic-programming-in-haskell.jpeg"
    assert select_thumbnail(html_path, [sole_jpeg]) == sole_jpeg

    exact = book_dir / "Dynamic_Programming_in_Haskell.jpg"
    other = book_dir / "aaa-cover.jpeg"
    assert select_thumbnail(html_path, [other, sole_jpeg, exact]) == exact

    assert select_thumbnail(html_path, [other, sole_jpeg]) == sole_jpeg

    dir_match = book_dir / "dynamic-programming-in-haskell.jpeg"
    second_html = book_dir / "Second_Edition.html"
    assert select_thumbnail(second_html, [other, dir_match]) == dir_match

    fallback_a = book_dir / "alpha.jpeg"
    fallback_b = book_dir / "beta.jpeg"
    assert select_thumbnail(second_html, [fallback_b, fallback_a]) is None


def test_plan_site_rejects_reserved_filenames(tmp_path: Path) -> None:
    """Fail when a textbook uses a reserved output filename."""
    result = plan_site(
        [DiscoveredBook(html_path=tmp_path / "book-a" / "INDEX.HTML", title="Fake")],
        root_dir=tmp_path,
    )
    assert isinstance(result, Err)
    assert isinstance(result.error, ReservedFilenameError)
    assert result.error.filename == "INDEX.HTML"


def test_plan_site_rejects_case_insensitive_duplicates(tmp_path: Path) -> None:
    """Fail when two textbooks collide on case-insensitive HTML basenames."""
    first = tmp_path / "book-a" / "Guide.html"
    second = tmp_path / "book-b" / "guide.HTML"
    result = plan_site(
        [
            DiscoveredBook(html_path=first, title="Guide A"),
            DiscoveredBook(html_path=second, title="Guide B"),
        ],
        root_dir=tmp_path,
    )
    assert isinstance(result, Err)
    assert isinstance(result.error, DuplicateFilenameError)
    assert result.error.normalized_name == "guide.html"
    assert result.error.paths == (first, second)


def test_plan_site_thumbnail_collisions_and_shared_directory_cover(
    tmp_path: Path,
) -> None:
    """Reject cross-directory JPEG collisions while allowing shared covers."""
    thumb_a = tmp_path / "book-a" / "cover.jpeg"
    thumb_b = tmp_path / "book-b" / "COVER.JPEG"
    colliding = plan_site(
        [
            DiscoveredBook(
                html_path=tmp_path / "book-a" / "Alpha.html",
                title="Alpha",
                thumbnail_path=thumb_a,
            ),
            DiscoveredBook(
                html_path=tmp_path / "book-b" / "Beta.html",
                title="Beta",
                thumbnail_path=thumb_b,
            ),
        ],
        root_dir=tmp_path,
    )
    assert isinstance(colliding, Err)
    assert isinstance(colliding.error, DuplicateFilenameError)
    assert colliding.error.normalized_name == "cover.jpeg"
    assert colliding.error.paths == (thumb_a, thumb_b)

    shared = plan_site(
        [
            DiscoveredBook(
                html_path=tmp_path / "book-a" / "Alpha.html",
                title="Alpha",
                thumbnail_path=thumb_a,
            ),
            DiscoveredBook(
                html_path=tmp_path / "book-a" / "Alpha2.html",
                title="Alpha 2",
                thumbnail_path=thumb_a,
            ),
        ],
        root_dir=tmp_path,
    )
    assert isinstance(shared, Ok)
    assert [entry.thumbnail_href for entry in shared.value.entries] == [
        "cover.jpeg",
        "cover.jpeg",
    ]


def test_plan_site_empty_library_guard(tmp_path: Path) -> None:
    """Fail on empty discovery by default unless allow_empty is enabled."""
    rejected = plan_site([], root_dir=tmp_path)
    assert isinstance(rejected, Err)
    assert isinstance(rejected.error, EmptyLibraryError)

    allowed = plan_site([], root_dir=tmp_path, allow_empty=True)
    assert isinstance(allowed, Ok)
    assert allowed.value.entries == ()


def test_main_flattens_html_and_jpeg_thumbnails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Flatten textbook HTML files and JPEG covers while ignoring PDF/EPUB."""
    book_a = tmp_path / "alpha-book"
    book_b = tmp_path / "beta-book"
    tests_dir = tmp_path / "tests"
    templates_dir = tmp_path / "templates"
    output_dir = tmp_path / "public"
    for directory in (book_a, book_b, tests_dir, templates_dir):
        directory.mkdir()

    (book_a / "Alpha.html").write_text(
        "<html><head><title>Alpha &amp; Co</title></head></html>",
        encoding="utf-8",
    )
    Image.new("RGB", (800, 1200), color=(35, 98, 77)).save(
        book_a / "cover.jpeg", format="JPEG"
    )
    (book_a / "alpha.pdf").write_bytes(b"%PDF-1.4")
    (book_b / "Beta.html").write_text(
        "<html><head><title>Beta</title></head></html>",
        encoding="utf-8",
    )
    (book_b / "beta.epub").write_bytes(b"epub")
    (tests_dir / "fixture.html").write_text(
        "<html><head><title>Fixture</title></head></html>",
        encoding="utf-8",
    )

    style_path = tmp_path / "public.css"
    style_path.write_text("body { margin: 0; }\n", encoding="utf-8")
    template_path = templates_dir / "index.html.j2"
    template_path.write_text(
        "<!DOCTYPE html><html><head><link href='{{ css_href }}'></head>"
        "<body>{% for entry in entries %}"
        "<article><a href='{{ entry.href }}'>"
        "{% if entry.thumbnail_href %}"
        "<img src='{{ entry.thumbnail_href }}' alt=''>"
        "{% endif %}"
        "<span>{{ entry.title }}</span></a></article>"
        "{% else %}{{ empty_message }}{% endfor %}</body></html>\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--root-dir",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
            "--template",
            str(template_path),
            "--style",
            str(style_path),
        ]
    )

    assert exit_code == 0
    assert capsys.readouterr().err == ""
    produced = {item.name for item in output_dir.iterdir()}
    assert produced == {
        "Alpha.html",
        "Beta.html",
        "cover.jpeg",
        "index.html",
        "public.css",
    }
    with Image.open(output_dir / "cover.jpeg") as resized:
        assert resized.size == (320, 480)
    index_text = (output_dir / "index.html").read_text(encoding="utf-8")
    assert "Alpha &amp; Co" in index_text
    assert "<img src='cover.jpeg' alt=''>" in index_text
    assert "Fixture" not in index_text


def test_main_returns_nonzero_on_duplicate_or_empty(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exit with status 1 and report diagnostics on invalid library layouts."""
    template_path = tmp_path / "index.html.j2"
    template_path.write_text("{{ empty_message }}\n", encoding="utf-8")
    style_path = tmp_path / "public.css"
    style_path.write_text("body {}\n", encoding="utf-8")
    output_dir = tmp_path / "public"

    empty_code = main(
        [
            "--root-dir",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
            "--template",
            str(template_path),
            "--style",
            str(style_path),
        ]
    )
    assert empty_code == 1
    assert "no HTML textbooks found" in capsys.readouterr().err

    (tmp_path / "book-one").mkdir()
    (tmp_path / "book-two").mkdir()
    (tmp_path / "book-one" / "Guide.html").write_text(
        "<title>One</title>", encoding="utf-8"
    )
    (tmp_path / "book-two" / "guide.html").write_text(
        "<title>Two</title>", encoding="utf-8"
    )

    dup_code = main(
        [
            "--root-dir",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
            "--template",
            str(template_path),
            "--style",
            str(style_path),
        ]
    )
    assert dup_code == 1
    assert "duplicate filename detected" in capsys.readouterr().err


@given(title=NON_BLANK_TEXT)
def test_property_parse_html_title_normalizes_whitespace(title: str) -> None:
    """Normalize arbitrary non-blank title text identically to split/join."""
    escaped = html.escape(title, quote=True)
    raw_html = f"<html><head><title>\n  {escaped}\t </title></head></html>"
    assert parse_html_title(raw_html, fallback="fallback") == " ".join(title.split())


@given(
    items=st.lists(
        st.tuples(SAFE_STEMS, NON_BLANK_TEXT, st.none() | SAFE_STEMS),
        min_size=1,
        max_size=12,
        unique_by=lambda triple: triple[0].casefold(),
    )
)
def test_property_plan_site_sorts_entries_and_escapes_html(
    items: list[tuple[str, str, str | None]],
) -> None:
    """Sort entries deterministically and escape titles and thumbnail alts."""
    seen_thumbs: set[str] = set()
    candidates: list[DiscoveredBook] = []
    for idx, (stem, title, thumb_stem) in enumerate(items):
        thumb_path: Path | None = None
        if thumb_stem is not None and thumb_stem.casefold() not in seen_thumbs:
            seen_thumbs.add(thumb_stem.casefold())
            thumb_path = Path(f"/books/dir-{idx}/{thumb_stem}.jpeg")
        candidates.append(
            DiscoveredBook(
                html_path=Path(f"/books/dir-{idx}/{stem}.html"),
                title=title,
                thumbnail_path=thumb_path,
            )
        )

    result = plan_site(candidates, root_dir=Path("/books"))
    assert isinstance(result, Ok)

    sort_keys = [
        (entry.title.casefold(), entry.href.casefold())
        for entry in result.value.entries
    ]
    assert sort_keys == sorted(sort_keys)

    xss_entries = [
        *result.value.entries,
        IndexEntry(
            title="<script>alert(1)</script>",
            href="xss.html",
            search_text="<script>alert(1)</script>",
            thumbnail_href="xss-cover.jpeg",
        ),
    ]
    rendered = render_index_html(
        "{% for e in entries %}<a href='{{ e.href }}'>"
        "{% if e.thumbnail_href %}"
        "<img src='{{ e.thumbnail_href }}' alt=''>"
        "{% endif %}{{ e.title }}</a>{% endfor %}",
        site_title="Library",
        css_href="public.css",
        entries=xss_entries,
    )
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "src='xss-cover.jpeg'" in rendered


@given(stem=SAFE_STEMS)
def test_property_case_insensitive_collisions_always_fail(stem: str) -> None:
    """Reject any case-only basename collision across textbook directories."""
    first = Path(f"/books/a/{stem.lower()}.html")
    second = Path(f"/books/b/{stem.upper()}.HTML")
    result = plan_site(
        [
            DiscoveredBook(html_path=first, title="First"),
            DiscoveredBook(html_path=second, title="Second"),
        ],
        root_dir=Path("/books"),
    )
    assert isinstance(result, Err)
    assert isinstance(result.error, DuplicateFilenameError)
