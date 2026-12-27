"""Exact text replacement in Drive text files (Utopica local patch)."""

import hashlib
from unittest.mock import AsyncMock, Mock, patch

import pytest

from gdrive.text_replace_tools import (
    TextReplacement,
    apply_replacements,
    replace_text_in_drive_file,
)

LONG = (
    "---\nactualizado: 2026-12-02\n---\n\n"
    + "Línea de relleno con acentos: ñ.\r\n" * 2500
    + "La meta es de $500K.\n"
    + "Otra línea.\n" * 2500
).encode("utf-8")


def _unwrap(tool):
    fn = getattr(tool, "fn", tool)
    while hasattr(fn, "__wrapped__"):
        fn = fn.__wrapped__
    return fn


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _service(md5_now, md5_after):
    service = Mock()
    service.files().get().execute.return_value = {"md5Checksum": md5_now}
    service.files().update().execute.return_value = {
        "id": "n1",
        "name": "nota.md",
        "md5Checksum": md5_after,
    }
    service.files.return_value.update.reset_mock()
    service.files.return_value.update.return_value.execute.return_value = {
        "id": "n1",
        "name": "nota.md",
        "md5Checksum": md5_after,
    }
    return service


async def _run(service, replacements, content=LONG, mime="text/markdown"):
    module = "gdrive.text_replace_tools."
    with (
        patch(module + "resolve_drive_item", new_callable=AsyncMock) as item,
        patch(module + "_download_file_bytes", new_callable=AsyncMock) as download,
    ):
        item.return_value = ("n1", {"name": "nota.md", "mimeType": mime})
        download.return_value = content
        return await _unwrap(replace_text_in_drive_file)(
            service=service,
            user_google_email="user@example.com",
            file_id="n1",
            replacements=[
                TextReplacement(old_text=a, new_text=b) for a, b in replacements
            ],
        )


@pytest.mark.asyncio
async def test_changes_two_lines_of_a_long_note_and_nothing_else():
    assert len(LONG) > 100_000
    expected = LONG.replace(b"2026-12-02", b"2026-12-26").replace(b"$500K", b"$300K")
    service = _service(_md5(LONG), _md5(expected))
    result = await _run(
        service,
        [
            ("actualizado: 2026-12-02", "actualizado: 2026-12-26"),
            ("La meta es de $500K.", "La meta es de $300K."),
        ],
    )
    media = service.files.return_value.update.call_args.kwargs["media_body"]
    assert media.getbytes(0, media.size()) == expected
    assert media.mimetype() == "text/markdown"
    assert "Replaced 2" in result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "pairs",
    [
        [("no está en la nota", "x")],
        [("Otra línea.", "x")],
        [("", "x")],
        [("La meta es de $500K.", "ok"), ("no está en la nota", "x")],
        [],
    ],
)
async def test_writes_nothing_unless_every_text_occurs_once(pairs):
    service = _service(_md5(LONG), "")
    with pytest.raises(ValueError):
        await _run(service, pairs)
    service.files.return_value.update.assert_not_called()


@pytest.mark.asyncio
async def test_writes_nothing_if_the_file_changed_meanwhile():
    service = _service("otro", "")
    with pytest.raises(ValueError, match="changed in Drive"):
        await _run(service, [("La meta es de $500K.", "x")])
    service.files.return_value.update.assert_not_called()


@pytest.mark.asyncio
async def test_reports_a_write_that_did_not_land():
    service = _service(_md5(LONG), "otro")
    with pytest.raises(ValueError, match="not the expected"):
        await _run(service, [("La meta es de $500K.", "x")])


@pytest.mark.asyncio
async def test_rejects_native_and_binary_files():
    with pytest.raises(ValueError, match="find_and_replace_doc"):
        await _run(Mock(), [("a", "b")], mime="application/vnd.google-apps.document")
    with pytest.raises(ValueError, match="UTF-8"):
        await _run(Mock(), [("a", "b")], content=b"\xff\xfe\x00")


def test_replacements_apply_in_order():
    pairs = [
        TextReplacement(old_text="a", new_text="b"),
        TextReplacement(old_text="b", new_text="c"),
    ]
    assert apply_replacements("a", pairs) == "c"


@pytest.mark.parametrize("text,old", [("aaa", "aa"), ("- x\n\n\n- y", "\n\n")])
def test_overlapping_matches_are_not_a_single_match(text, old):
    with pytest.raises(ValueError, match="more than once"):
        apply_replacements(text, [TextReplacement(old_text=old, new_text="Z")])
