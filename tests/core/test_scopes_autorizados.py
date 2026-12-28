"""Utopica: una cuenta ya conectada sigue entrando aunque upstream pida permisos nuevos."""

import json
from pathlib import Path

import pytest
from fastmcp.server.auth import AccessToken
from starlette.testclient import TestClient

import core.server as server_module
from auth.scopes import SCOPES, TOOL_READONLY_SCOPES_MAP, TOOL_SCOPES_MAP

# Lo que las cuentas conectadas autorizaron antes de la version 2.11.2.
AUTORIZADOS = json.loads(
    (Path(__file__).parent / "scopes_cuenta_conectada.json").read_text()
)


@pytest.fixture
def servidor(monkeypatch):
    monkeypatch.setenv("MCP_ENABLE_OAUTH21", "true")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "secreto-de-prueba")
    monkeypatch.setenv("WORKSPACE_MCP_OAUTH_PROXY_STORAGE_BACKEND", "memory")
    monkeypatch.setenv("WORKSPACE_EXTERNAL_URL", "https://conector.example.test")
    monkeypatch.delenv("EXTERNAL_OAUTH21_PROVIDER", raising=False)
    monkeypatch.setattr(server_module, "get_transport_mode", lambda: "streamable-http")
    monkeypatch.setattr(server_module, "_auth_provider", server_module._auth_provider)
    monkeypatch.setattr(server_module.server, "auth", server_module.server.auth)
    todos = set(SCOPES)
    for mapa in (TOOL_SCOPES_MAP, TOOL_READONLY_SCOPES_MAP):
        for scopes in mapa.values():
            todos |= set(scopes)
    monkeypatch.setattr(server_module, "get_current_scopes", lambda: sorted(todos))
    from auth.oauth_config import reload_oauth_config

    reload_oauth_config()
    server_module.configure_server_for_http()
    provider = server_module.server.auth

    async def verificar(token):
        return AccessToken(token=token, client_id="claude", scopes=AUTORIZADOS)

    monkeypatch.setattr(provider, "verify_token", verificar)
    monkeypatch.setattr(provider, "load_access_token", verificar, raising=False)
    yield provider
    server_module.set_auth_provider(None)
    monkeypatch.undo()
    reload_oauth_config()


def test_cuenta_conectada_no_necesita_reconectar(servidor):
    from fastmcp.server.http import create_streamable_http_app

    app = create_streamable_http_app(
        server=server_module.server,
        streamable_http_path="/mcp",
        auth=servidor,
        stateless_http=True,
        json_response=True,
    )
    with TestClient(app, base_url="https://conector.example.test") as cliente:
        r = cliente.post(
            "/mcp",
            headers={
                "Authorization": "Bearer prueba",
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "prueba", "version": "1"},
                },
            },
        )
    assert r.status_code == 200, r.text


def test_no_se_exige_ni_se_ofrece_un_permiso_sin_autorizar(servidor):
    assert set(servidor.required_scopes) <= set(AUTORIZADOS)
    assert set(servidor.client_registration_options.default_scopes) <= set(AUTORIZADOS)
