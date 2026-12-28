"""Parche local de Utopica (no viene de upstream): permisos de Google que las
cuentas conectadas ya autorizaron.

El servidor exige en cada llamada todos los permisos de esta lista (ver el parche
en core/server.py). Si upstream agrega uno que nadie ha autorizado y se exigiera
de inmediato, Claude rechazaria TODAS las herramientas hasta reconectar cada
cuenta: paso el 27-dic-2026 con contacts.other.readonly. Por eso un permiso nuevo
no se pide ni se exige hasta agregarlo aqui a proposito, sabiendo que obliga a
reconectar. Mientras tanto solo falla la herramienta que lo necesita.
"""

import logging
from typing import Iterable, List

logger = logging.getLogger(__name__)

SCOPES_AUTORIZADOS = frozenset(
    {
        "https://www.googleapis.com/auth/calendar",
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/calendar.readonly",
        "https://www.googleapis.com/auth/chat.memberships.readonly",
        "https://www.googleapis.com/auth/chat.messages",
        "https://www.googleapis.com/auth/chat.messages.readonly",
        "https://www.googleapis.com/auth/chat.spaces",
        "https://www.googleapis.com/auth/chat.spaces.readonly",
        "https://www.googleapis.com/auth/contacts",
        "https://www.googleapis.com/auth/contacts.readonly",
        "https://www.googleapis.com/auth/cse",
        "https://www.googleapis.com/auth/documents",
        "https://www.googleapis.com/auth/documents.readonly",
        "https://www.googleapis.com/auth/drive",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/drive.readonly",
        "https://www.googleapis.com/auth/forms.body",
        "https://www.googleapis.com/auth/forms.body.readonly",
        "https://www.googleapis.com/auth/forms.responses.readonly",
        "https://www.googleapis.com/auth/gmail.compose",
        "https://www.googleapis.com/auth/gmail.labels",
        "https://www.googleapis.com/auth/gmail.modify",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/gmail.settings.basic",
        "https://www.googleapis.com/auth/presentations",
        "https://www.googleapis.com/auth/presentations.readonly",
        "https://www.googleapis.com/auth/script.deployments",
        "https://www.googleapis.com/auth/script.deployments.readonly",
        "https://www.googleapis.com/auth/script.external_request",
        "https://www.googleapis.com/auth/script.metrics",
        "https://www.googleapis.com/auth/script.processes",
        "https://www.googleapis.com/auth/script.projects",
        "https://www.googleapis.com/auth/script.projects.readonly",
        "https://www.googleapis.com/auth/script.scriptapp",
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/tasks",
        "https://www.googleapis.com/auth/tasks.readonly",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
        "openid",
    }
)


def solo_autorizados(scopes: Iterable[str]) -> List[str]:
    """Quita los permisos que las cuentas conectadas aun no autorizan."""
    scopes = set(scopes)
    nuevos = sorted(scopes - SCOPES_AUTORIZADOS)
    if nuevos:
        logger.warning(
            "Permisos nuevos sin pedir ni exigir hasta agregarlos a "
            "auth/scopes_autorizados.py: %s",
            ", ".join(nuevos),
        )
    return sorted(scopes & SCOPES_AUTORIZADOS)
