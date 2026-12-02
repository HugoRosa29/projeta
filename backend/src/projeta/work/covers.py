"""Imagem de capa do projeto: quem vê o projeto vê a capa; só quem gerencia troca ou remove."""

from ..db import Ctx
from ..errors import BadRequestError, ForbiddenError
from ..identity.access import project_access
from ..identity.photos import sniff_type  # mesma checagem de conteúdo da foto de perfil

MAX_BYTES = 3 * 1024 * 1024


def set_cover(ctx: Ctx, project_id: str, data: bytes) -> dict:
    a = project_access(ctx, project_id, lock=True)
    if not a.can_manage:
        raise ForbiddenError()
    if not data:
        raise BadRequestError("Nenhuma imagem foi enviada. Escolha um arquivo PNG, JPEG ou WebP.")
    if len(data) > MAX_BYTES:
        raise BadRequestError("A imagem passa de 3 MB. Escolha uma menor ou reduza o tamanho dela.")
    ctype = sniff_type(data)
    if not ctype:
        raise BadRequestError("Formato não aceito. Envie uma imagem PNG, JPEG ou WebP.")
    ctx.run(
        "INSERT INTO project_covers(project_id, content_type, data) VALUES (%s,%s,%s) AS new "
        "ON DUPLICATE KEY UPDATE content_type=new.content_type, "
        "data=new.data, updated_at=UTC_TIMESTAMP(6)",
        (project_id, ctype, data),
    )
    row = ctx.one("SELECT updated_at FROM project_covers WHERE project_id = %s", (project_id,))
    assert row
    return {"cover_version": row["updated_at"]}


def get_cover(ctx: Ctx, project_id: str) -> dict | None:
    project_access(ctx, project_id)  # mesma regra de leitura do projeto
    return ctx.one(
        "SELECT content_type, data, updated_at FROM project_covers WHERE project_id=%s",
        (project_id,),
    )


def delete_cover(ctx: Ctx, project_id: str) -> None:
    a = project_access(ctx, project_id, lock=True)
    if not a.can_manage:
        raise ForbiddenError()
    ctx.run("DELETE FROM project_covers WHERE project_id=%s", (project_id,))
