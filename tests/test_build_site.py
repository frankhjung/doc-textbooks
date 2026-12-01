"""Unit and property-based tests for the textbook static site builder."""

import html
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from PIL import Image, UnidentifiedImageError
from scripts.build_site import (
    BuildConfig,
    DuplicateFilenameError,
    EmptyLibraryError,
    ReservedFilenameError,
    TextbookEdition,
    discover_books,
    main,
    parse_html_title,
    plan_site,
    publish_site,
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


def test_parse_html_title_ignores_comments_and_nested_ancestors() -> None:
    """Ignore title tags inside comments, nested SVG, and templates."""
    raw = (
        "<html><head>"
        "<!-- <title>Comment Title</title> -->"
        "</head><body>"
        "</svg>"
        "<svg><svg><title>Inner SVG</title></svg>"
        "<title>Outer SVG</title></svg>"
        "<template><title>Template Title</title></template>"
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


def test_discover_books_excludes_hidden_infra_and_symlinks(
    tmp_path: Path,
) -> None:
    """Discover only non-hidden, non-symlink HTML textbooks in valid dirs."""
    excluded = (
        ".git",
        ".github",
        ".venv",
        "__pycache__",
        "_drafts",
        "docs",
        "public",
        "scripts",
        "tests",
    )
    for name in excluded:
        directory = tmp_path / name
        directory.mkdir()
        (directory / f"{name.strip('._') or 'ignored'}.html").write_text(
            "<title>Ignored</title>",
            encoding="utf-8",
        )

    valid_dir = tmp_path / "dynamic-programming-in-haskell"
    valid_dir.mkdir()
    valid_html = valid_dir / "Dynamic_Programming_in_Haskell.html"
    valid_html.write_text("<title>Dynamic Programming</title>", encoding="utf-8")
    (valid_dir / ".hidden.html").write_text("<title>Hidden</title>", encoding="utf-8")

    linked_html = valid_dir / "linked.html"
    linked_html.symlink_to(valid_html)

    linked_dir = tmp_path / "linked-book"
    linked_dir.symlink_to(valid_dir)

    discovered = discover_books(tmp_path)
    assert discovered == (
        TextbookEdition(
            html_path=valid_html,
            title="Dynamic Programming",
            thumbnail_path=None,
        ),
    )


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
    source_path = tmp_path / "book-a" / "INDEX.HTML"
    result = plan_site(
        [TextbookEdition(html_path=source_path, title="Fake")],
        root_dir=tmp_path,
    )
    assert isinstance(result, ReservedFilenameError)
    assert result.filename == "INDEX.HTML"
    assert result.source_path == source_path


def test_plan_site_rejects_case_insensitive_duplicates(tmp_path: Path) -> None:
    """Fail when two textbooks collide on case-insensitive HTML basenames."""
    first = tmp_path / "book-a" / "Guide.html"
    second = tmp_path / "book-b" / "guide.HTML"
    result = plan_site(
        [
            TextbookEdition(html_path=first, title="Guide A"),
            TextbookEdition(html_path=second, title="Guide B"),
        ],
        root_dir=tmp_path,
    )
    assert isinstance(result, DuplicateFilenameError)
    assert result.normalized_name == "guide.html"
    assert result.paths == (first, second)


def test_plan_site_thumbnail_collisions_and_shared_directory_cover(
    tmp_path: Path,
) -> None:
    """Reject cross-directory JPEG collisions while allowing shared covers."""
    thumb_a = tmp_path / "book-a" / "cover.jpeg"
    thumb_b = tmp_path / "book-b" / "COVER.JPEG"
    colliding = plan_site(
        [
            TextbookEdition(
                html_path=tmp_path / "book-a" / "Alpha.html",
                title="Alpha",
                thumbnail_path=thumb_a,
            ),
            TextbookEdition(
                html_path=tmp_path / "book-b" / "Beta.html",
                title="Beta",
                thumbnail_path=thumb_b,
            ),
        ],
        root_dir=tmp_path,
    )
    assert isinstance(colliding, DuplicateFilenameError)
    assert colliding.normalized_name == "cover.jpeg"
    assert colliding.paths == (thumb_a, thumb_b)

    shared = plan_site(
        [
            TextbookEdition(
                html_path=tmp_path / "book-a" / "Alpha.html",
                title="Alpha",
                thumbnail_path=thumb_a,
            ),
            TextbookEdition(
                html_path=tmp_path / "book-a" / "Alpha2.html",
                title="Alpha 2",
                thumbnail_path=thumb_a,
            ),
        ],
        root_dir=tmp_path,
    )
    assert isinstance(shared, tuple)
    assert [entry.thumbnail_href for entry in shared] == [
        "cover.jpeg",
        "cover.jpeg",
    ]


def test_plan_site_empty_library_guard(tmp_path: Path) -> None:
    """Fail on empty discovery by default unless allow_empty is enabled."""
    rejected = plan_site([], root_dir=tmp_path)
    assert isinstance(rejected, EmptyLibraryError)
    assert rejected.root_dir == tmp_path

    allowed = plan_site([], root_dir=tmp_path, allow_empty=True)
    assert allowed == ()


def test_main_flattens_html_and_jpeg_thumbnails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Flatten textbook HTML files and JPEG covers while ignoring PDF/EPUB."""
    book_a = tmp_path / "alpha-book"
    book_b = tmp_path / "beta-book"
    tests_dir = tmp_path / "tests"
    output_dir = tmp_path / "public"
    for directory in (book_a, book_b, tests_dir):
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

    exit_code = main(
        [
            "--root-dir",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
            "--style",
            str(style_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert captured.out.splitlines() == [
        "Processing: Alpha & Co (Alpha.html, thumbnail: cover.jpeg)",
        "Processing: Beta (Beta.html, no thumbnail)",
        f"Built 2 textbooks in {output_dir}",
    ]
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
    assert 'src="cover.jpeg"' in index_text
    assert 'alt=""' in index_text
    assert 'id="book-search"' in index_text
    assert 'href="public.css"' in index_text
    assert "Fixture" not in index_text


def test_main_returns_nonzero_on_duplicate_or_empty(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exit with status 1 and report diagnostics on invalid library layouts."""
    style_path = tmp_path / "public.css"
    style_path.write_text("body {}\n", encoding="utf-8")
    output_dir = tmp_path / "public"

    empty_code = main(
        [
            "--root-dir",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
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
            "--style",
            str(style_path),
        ]
    )
    assert dup_code == 1
    assert "duplicate filename detected" in capsys.readouterr().err


def test_render_index_html_empty_and_mixed_editions() -> None:
    """Render empty state and mixed thumbnail/no-thumbnail editions safely."""
    empty_html = render_index_html(
        [],
        site_title='Books & "Notes"',
        css_href="site.css?v=1&2",
        empty_message="<No books>",
    )
    assert empty_html.endswith("\n")
    assert "<title>Books &amp; &quot;Notes&quot;</title>" in empty_html
    assert 'href="site.css?v=1&amp;2"' in empty_html
    assert '<p class="empty-state">&lt;No books&gt;</p>' in empty_html
    assert 'class="book-card"' not in empty_html
    assert 'id="book-search"' in empty_html

    editions = [
        TextbookEdition(
            html_path=Path("/books/a/WithCover.html"),
            title='A & "B"',
            thumbnail_path=Path("/books/a/cover.jpeg"),
        ),
        TextbookEdition(
            html_path=Path("/books/b/Plain.html"),
            title="Plain Edition",
            thumbnail_path=None,
        ),
    ]
    rendered = render_index_html(editions)
    assert rendered.endswith("\n")
    assert rendered.count('class="book-card"') == 2
    assert rendered.count('class="book-thumb-frame"') == 1
    assert 'src="cover.jpeg"' in rendered
    assert 'alt=""' in rendered
    assert "A &amp; &quot;B&quot;" in rendered
    assert "Plain Edition" in rendered


def test_publish_site_replaces_existing_output_atomically(tmp_path: Path) -> None:
    """Replace existing output directory without leaving staging remnants."""
    output_dir = tmp_path / "public"
    output_dir.mkdir()
    (output_dir / "stale.html").write_text("stale", encoding="utf-8")

    book_dir = tmp_path / "alpha-book"
    book_dir.mkdir()
    html_path = book_dir / "Alpha.html"
    html_path.write_text("<title>Alpha</title>", encoding="utf-8")
    style_path = tmp_path / "public.css"
    style_path.write_text("body { margin: 0; }\n", encoding="utf-8")

    config = BuildConfig(
        root_dir=tmp_path,
        output_dir=output_dir,
        style_path=style_path,
        css_href="public.css",
        site_title="Textbook Index",
        allow_empty=False,
    )
    messages: list[str] = []
    publish_site(
        [TextbookEdition(html_path=html_path, title="Alpha")],
        config,
        on_progress=messages.append,
    )

    assert messages == [
        "Processing: Alpha (Alpha.html, no thumbnail)",
        f"Built 1 textbook in {output_dir}",
    ]

    assert not (output_dir / "stale.html").exists()
    assert (output_dir / "Alpha.html").is_file()
    assert (output_dir / "index.html").is_file()
    assert (output_dir / "public.css").is_file()
    assert list(tmp_path.glob(".public-stage.*")) == []


def test_publish_site_preserves_existing_output_on_failure(tmp_path: Path) -> None:
    """Leave prior output intact and remove staging dir when writing fails."""
    output_dir = tmp_path / "public"
    output_dir.mkdir()
    previous_file = output_dir / "previous.html"
    previous_file.write_text("keep me", encoding="utf-8")

    book_dir = tmp_path / "alpha-book"
    book_dir.mkdir()
    html_path = book_dir / "Alpha.html"
    html_path.write_text("<title>Alpha</title>", encoding="utf-8")
    bad_jpeg = book_dir / "bad.jpeg"
    bad_jpeg.write_bytes(b"not-a-jpeg")
    style_path = tmp_path / "public.css"
    style_path.write_text("body {}\n", encoding="utf-8")

    config = BuildConfig(
        root_dir=tmp_path,
        output_dir=output_dir,
        style_path=style_path,
        css_href="public.css",
        site_title="Textbook Index",
        allow_empty=False,
    )
    edition = TextbookEdition(
        html_path=html_path,
        title="Alpha",
        thumbnail_path=bad_jpeg,
    )

    with pytest.raises(UnidentifiedImageError):
        publish_site([edition], config)

    assert previous_file.read_text(encoding="utf-8") == "keep me"
    assert list(tmp_path.glob(".public-stage.*")) == []


def test_main_uses_derived_output_and_style_defaults(tmp_path: Path) -> None:
    """Derive output directory and stylesheet path from root directory."""
    book_dir = tmp_path / "alpha-book"
    book_dir.mkdir()
    (book_dir / "Alpha.html").write_text("<title>Alpha</title>", encoding="utf-8")
    (tmp_path / "public.css").write_text("body {}\n", encoding="utf-8")

    exit_code = main(["--root-dir", str(tmp_path)])

    assert exit_code == 0
    assert (tmp_path / "public" / "index.html").is_file()


def test_main_rejects_output_dir_matching_root_dir(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject builds where output directory resolves to the root directory."""
    (tmp_path / "public.css").write_text("body {}\n", encoding="utf-8")

    exit_code = main(["--root-dir", str(tmp_path), "--output-dir", str(tmp_path)])

    assert exit_code == 1
    assert "output directory must differ from root directory" in capsys.readouterr().err


@given(title=NON_BLANK_TEXT)
def test_property_parse_html_title_normalizes_whitespace(title: str) -> None:
    """Normalise arbitrary non-blank title text identically to split/join."""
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
    candidates: list[TextbookEdition] = []
    for idx, (stem, title, thumb_stem) in enumerate(items):
        thumb_path: Path | None = None
        if thumb_stem is not None and thumb_stem.casefold() not in seen_thumbs:
            seen_thumbs.add(thumb_stem.casefold())
            thumb_path = Path(f"/books/dir-{idx}/{thumb_stem}.jpeg")
        candidates.append(
            TextbookEdition(
                html_path=Path(f"/books/dir-{idx}/{stem}.html"),
                title=title,
                thumbnail_path=thumb_path,
            )
        )

    result = plan_site(candidates, root_dir=Path("/books"))
    assert isinstance(result, tuple)

    sort_keys = [(entry.title.casefold(), entry.href.casefold()) for entry in result]
    assert sort_keys == sorted(sort_keys)
    assert all(entry.search_text == entry.title.lower() for entry in result)

    xss_entries = [
        *result,
        TextbookEdition(
            html_path=Path("/books/xss/xss.html"),
            title="<script>alert(1)</script>",
            thumbnail_path=Path("/books/xss/xss-cover.jpeg"),
        ),
    ]
    rendered = render_index_html(
        xss_entries,
        site_title="Library",
        css_href="public.css",
    )
    assert "<script>alert(1)</script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert 'src="xss-cover.jpeg"' in rendered
    assert 'alt=""' in rendered
    assert rendered.endswith("\n")


@given(stem=SAFE_STEMS)
def test_property_case_insensitive_collisions_always_fail(stem: str) -> None:
    """Reject any case-only basename collision across textbook directories."""
    first = Path(f"/books/a/{stem.lower()}.html")
    second = Path(f"/books/b/{stem.upper()}.HTML")
    result = plan_site(
        [
            TextbookEdition(html_path=first, title="First"),
            TextbookEdition(html_path=second, title="Second"),
        ],
        root_dir=Path("/books"),
    )
    assert isinstance(result, DuplicateFilenameError)
