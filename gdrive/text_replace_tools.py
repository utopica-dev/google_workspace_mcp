"""Utopica local patch: exact text replacement inside a Drive text file.

Lives in its own module so the weekly upstream merge never conflicts with it.
``gdrive.drive_tools`` imports it at the end, which registers the tool.
"""

import asyncio
import hashlib
import io
import logging
from typing import List

from googleapiclient.http import MediaIoBaseUpload
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from auth.service_decorator import require_google_service
from core.server import server
from core.utils import GOOGLE_API_WRITE_RETRIES, handle_http_errors
from gdrive.drive_helpers import (
    _download_file_bytes,
    _get_content_update_lock,
    resolve_drive_item,
)

logger = logging.getLogger(__name__)

GOOGLE_APPS_MIME_PREFIX = "application/vnd.google-apps."


class TextReplacement(BaseModel):
    """One exact replacement."""

    old_text: str = Field(
        description="Text to replace, copied exactly from the file. Must occur once."
    )
    new_text: str = Field(description="Text to put in its place. Empty deletes it.")


def apply_replacements(text: str, replacements: List[TextReplacement]) -> str:
    """Apply every replacement in order, or raise without a partial result."""
    if not replacements:
        raise ValueError("Give at least one replacement.")
    for number, item in enumerate(replacements, start=1):
        if not item.old_text:
            raise ValueError(f"Replacement {number}: old_text is empty.")
        first = text.find(item.old_text)
        # find/rfind instead of count(), which misses overlapping matches.
        if first == -1 or first != text.rfind(item.old_text):
            found = "does not occur" if first == -1 else "occurs more than once"
            raise ValueError(
                f"Replacement {number}: old_text {found}. "
                "Nothing was written. Copy the text exactly, with enough around it "
                "to make it unique."
            )
        text = text.replace(item.old_text, item.new_text)
    return text


@server.tool(
    title="Replace Text in Drive File",
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=False,
        openWorldHint=True,
    ),
)
@handle_http_errors(
    "replace_text_in_drive_file", is_read_only=False, service_type="drive"
)
@require_google_service("drive", "drive_file")
async def replace_text_in_drive_file(
    service,
    user_google_email: str,
    file_id: str,
    replacements: List[TextReplacement],
) -> str:
    """
    Replaces exact pieces of text inside a UTF-8 text file in Drive (.md, .txt, .json).

    Send only the old and the new text, never the whole file, so it works on files of
    any length. Every old_text must occur exactly once; otherwise nothing is written.
    All replacements of one call are saved together, and the rest of the file stays
    byte for byte the same. For a Google Doc use find_and_replace_doc.

    Args:
        user_google_email (str): The user's Google email address. Required.
        file_id (str): The ID of the file to change. Required.
        replacements (List[TextReplacement]): Replacements, applied in order.

    Returns:
        str: Confirmation with the number of replacements and the size before and after.
    """
    logger.info(
        f"[replace_text_in_drive_file] {len(replacements)} replacement(s) in {file_id}"
    )
    file_id, meta = await resolve_drive_item(
        service, file_id, extra_fields="name, mimeType, md5Checksum"
    )
    name, mime_type = meta.get("name", file_id), meta.get("mimeType") or "text/plain"
    if mime_type.startswith(GOOGLE_APPS_MIME_PREFIX):
        raise ValueError(
            f"'{name}' is a native Google file. Use find_and_replace_doc instead."
        )

    async with _get_content_update_lock(file_id):
        before = await _download_file_bytes(service, file_id)
        try:
            text = before.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"'{name}' is not a UTF-8 text file.") from exc
        after = apply_replacements(text, replacements).encode("utf-8")
        if after == before:
            return f"No change: the new text equals the old text in '{name}'."

        # Someone may have saved the file between the download and this write.
        current = await asyncio.to_thread(
            service.files()
            .get(fileId=file_id, supportsAllDrives=True, fields="md5Checksum")
            .execute
        )
        if current.get("md5Checksum") != hashlib.md5(before).hexdigest():  # noqa: S324
            raise ValueError(
                f"'{name}' changed in Drive meanwhile. Nothing was written: read it again."
            )

        updated = await asyncio.to_thread(
            service.files()
            .update(
                fileId=file_id,
                supportsAllDrives=True,
                media_body=MediaIoBaseUpload(
                    io.BytesIO(after), mimetype=mime_type, resumable=True
                ),
                fields="id, name, md5Checksum, webViewLink",
            )
            .execute,
            num_retries=GOOGLE_API_WRITE_RETRIES,
        )
    if updated.get("md5Checksum") != hashlib.md5(after).hexdigest():  # noqa: S324
        raise ValueError(
            f"Drive accepted the write to '{name}' but its content is not the expected "
            "one. Read the file before changing it again."
        )
    return (
        f"Replaced {len(replacements)} piece(s) of text in '{name}' (ID: {file_id}). "
        f"Size: {len(before)} -> {len(after)} bytes. The rest is unchanged. "
        f"Link: {updated.get('webViewLink', '#')}"
    )
