"""Arquivos do projeto, guardados no FileHub.

Acesso (sempre no servidor, igual ao resto do projeto):
- listar e baixar: quem vê o projeto (inclusive quem o recebeu pelo organograma, só leitura);
- enviar: `task.write` vinculado ao projeto ativo (`can_write`) — quem toca o trabalho anexa
  o documento do trabalho;
- excluir: quem gerencia o projeto, ou quem enviou o arquivo e ainda pode escrever nele.

Arquivo de outro projeto responde 403, igual ao inexistente. O ID do FileHub não sai daqui.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from ..db import Ctx
from ..errors import BadRequestError, ForbiddenError
from ..identity.access import ProjectAccess, is_uuid, project_access
from ..identity.photos import sniff_type
from ..settings import get_settings
from . import filehub
from .activity import log_activity

logger = logging.getLogger(__name__)

NAME_MAX = 180
# Um projeto com centenas de anexos pede um repositório de documentos, não uma aba.
MAX_FILES = 300

_ZIP = b"PK\x03\x04"
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # .doc/.xls/.ppt antigos

# Extensão -> (MIME servido, assinatura esperada). O tipo é decidido pela extensão *e*
# conferido pelo conteúdo: renomear um executável para .pdf não passa. HTML e SVG ficam de fora
# (podem carregar script). A lista de tipos aceitos no FileHub (domínio 557 da chave) também
# precisa conter a extensão; ele recusa o que não estiver lá.
TYPES: dict[str, tuple[str, str]] = {
    "pdf": ("application/pdf", "pdf"),
    "png": ("image/png", "image"),
    "jpg": ("image/jpeg", "image"),
    "jpeg": ("image/jpeg", "image"),
    "webp": ("image/webp", "image"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "zip"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "zip"),
    "odt": ("application/vnd.oasis.opendocument.text", "zip"),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", "zip"),
    "odp": ("application/vnd.oasis.opendocument.presentation", "zip"),
    "doc": ("application/msword", "ole"),
    "xls": ("application/vnd.ms-excel", "ole"),
    "ppt": ("application/vnd.ms-powerpoint", "ole"),
    "txt": ("text/plain", "text"),
    "csv": ("text/csv", "text"),
}

_SELECT = """SELECT CAST(f.id AS CHAR) AS id, f.name, f.content_type, f.size_bytes, f.created_at,
  CAST(f.uploaded_by AS CHAR) AS uploaded_by, u.name AS uploaded_by_name
  FROM project_files f LEFT JOIN users u ON u.id = f.uploaded_by"""


def max_bytes() -> int:
    return get_settings().filehub_max_mb * 1024 * 1024


def _clean_name(raw: str) -> str:
    # Só o nome final (sem pasta do cliente), sem caracteres de controle, espaços normalizados.
    name = re.split(r"[\\/]", raw or "")[-1]
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = " ".join(name.split()).strip(" .")
    if not name:
        raise BadRequestError("O arquivo veio sem nome. Renomeie o arquivo e envie de novo.")
    if len(name) > NAME_MAX:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: NAME_MAX - len(ext) - 1] + dot + ext) if dot else name[:NAME_MAX]
    return name


def _looks_like(data: bytes, kind: str) -> bool:
    if kind == "pdf":
        return data.startswith(b"%PDF-")
    if kind == "image":
        return sniff_type(data) is not None
    if kind == "zip":
        return data.startswith(_ZIP)
    if kind == "ole":
        return data.startswith(_OLE)
    # Texto: sem byte nulo nos primeiros KB (binário disfarçado de .txt/.csv).
    return b"\x00" not in data[:8192]


def _type_of(name: str, data: bytes) -> str:
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    accepted = ", ".join(sorted(TYPES))
    if ext not in TYPES:
        raise BadRequestError(f"Tipo de arquivo não aceito. Envie um destes: {accepted}.")
    mime, kind = TYPES[ext]
    if not _looks_like(data, kind):
        raise BadRequestError(
            f"O conteúdo do arquivo não corresponde à extensão .{ext}. "
            "Confira se o arquivo não está corrompido ou com a extensão trocada."
        )
    if kind == "image":
        mime = sniff_type(data) or mime  # .jpg que é PNG é servido como PNG
    return mime


def _row(f: dict, a: ProjectAccess, user_id: str) -> dict:
    mine = f["uploaded_by"] == user_id
    return {**f, "can_delete": a.can_manage or (a.can_write and mine)}


def list_files(ctx: Ctx, project_id: str) -> dict:
    a = project_access(ctx, project_id)
    rows = ctx.all(f"{_SELECT} WHERE f.project_id = %s ORDER BY f.created_at DESC", (project_id,))
    return {
        "files": [_row(f, a, ctx.user_id) for f in rows],
        "enabled": filehub.enabled(),
        "can_write": a.can_write,
        "max_mb": get_settings().filehub_max_mb,
        "accept": sorted(TYPES),
    }


def add_file(ctx: Ctx, project_id: str, filename: str, data: bytes) -> dict:
    """Valida, manda ao FileHub (antivírus) e registra no projeto.

    O envio ao FileHub acontece antes do INSERT. Se o registro falhar depois, o arquivo é
    expirado lá para não ficar órfão.
    """
    a = project_access(ctx, project_id)
    if not a.can_write:
        raise ForbiddenError()
    if not data:
        raise BadRequestError("O arquivo está vazio. Escolha outro arquivo.")
    limit = get_settings().filehub_max_mb
    if len(data) > max_bytes():
        raise BadRequestError(f"O arquivo passa de {limit} MB. Envie um arquivo menor.")
    name = _clean_name(filename)
    mime = _type_of(name, data)
    count = ctx.one("SELECT count(*) AS n FROM project_files WHERE project_id = %s", (project_id,))
    assert count
    if count["n"] >= MAX_FILES:
        raise BadRequestError(
            f"O projeto já tem {MAX_FILES} arquivos. Exclua os que não servem mais antes de enviar."
        )

    stored = filehub.upload(data, mime)
    try:
        row = ctx.one(
            "INSERT INTO project_files(project_id, filehub_id, name, content_type, size_bytes, "
            "uploaded_by) VALUES (%s,%s,%s,%s,%s,%s) RETURNING CAST(id AS CHAR) AS id",
            (project_id, stored.file_id, name, mime, stored.size, ctx.user_id),
        )
        assert row
        log_activity(
            ctx,
            str(a.project["workspace_id"]),
            "project.file_added",
            project_id,
            data={"name": name},
        )
        f = ctx.one(f"{_SELECT} WHERE f.id = %s", (row["id"],))
        assert f
    except Exception:
        filehub.expire(stored.file_id)
        raise
    return _row(f, a, ctx.user_id)


def _find(ctx: Ctx, project_id: str, file_id: str) -> tuple[ProjectAccess, dict]:
    a = project_access(ctx, project_id)
    if not is_uuid(file_id):
        raise ForbiddenError()
    f = ctx.one(
        "SELECT CAST(id AS CHAR) AS id, filehub_id, name, content_type, CAST(uploaded_by AS CHAR) AS uploaded_by "
        "FROM project_files WHERE id = %s AND project_id = %s",
        (file_id, project_id),
    )
    if not f:
        raise ForbiddenError()
    return a, f


def open_file(ctx: Ctx, project_id: str, file_id: str) -> dict:
    """Conteúdo para download. O tipo servido é o registrado aqui, não o que o FileHub manda."""
    _, f = _find(ctx, project_id, file_id)
    data = filehub.download(f["filehub_id"])
    return {"name": f["name"], "content_type": f["content_type"], "data": data}


def delete_file(ctx: Ctx, project_id: str, file_id: str) -> None:
    a, f = _find(ctx, project_id, file_id)
    if not (a.can_manage or (a.can_write and f["uploaded_by"] == ctx.user_id)):
        raise ForbiddenError()
    ctx.run("DELETE FROM project_files WHERE id = %s", (file_id,))
    log_activity(
        ctx,
        str(a.project["workspace_id"]),
        "project.file_removed",
        project_id,
        data={"name": f["name"]},
    )
    # O acesso já acabou com a linha apagada; expirar no FileHub é só higiene (falha é tolerada).
    if not filehub.expire(f["filehub_id"]):
        logger.warning("Arquivo removido do projeto, mas não expirado no FileHub")
