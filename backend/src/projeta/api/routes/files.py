from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from starlette.concurrency import run_in_threadpool

from ...db import uow
from ...errors import BadRequestError
from ...settings import get_settings
from ...work import files
from ..deps import current_user

router = APIRouter(tags=["files"])


@router.get("/projects/{project_id}/files")
def list_(project_id: str, user: dict = Depends(current_user)) -> dict:
    with uow(user["id"]) as ctx:
        return files.list_files(ctx, project_id)


@router.post("/projects/{project_id}/files", status_code=201)
async def upload(
    project_id: str, name: str, request: Request, user: dict = Depends(current_user)
) -> dict:
    # Corpo é o arquivo cru (sem multipart); o nome vem na query. Recusa antes de ler tudo
    # quando o tamanho declarado já passa do teto.
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > files.max_bytes() + 1024:
        limit = get_settings().filehub_max_mb
        raise BadRequestError(f"O arquivo passa de {limit} MB. Envie um arquivo menor.")
    data = await request.body()

    def run() -> dict:
        with uow(user["id"]) as ctx:
            return files.add_file(ctx, project_id, name, data)

    return await run_in_threadpool(run)


@router.get("/projects/{project_id}/files/{file_id}")
def download(project_id: str, file_id: str, user: dict = Depends(current_user)) -> Response:
    with uow(user["id"]) as ctx:
        f = files.open_file(ctx, project_id, file_id)
    # Sempre anexo (nunca aberto inline no domínio do app) e sem farejar tipo no navegador.
    ascii_name = f["name"].encode("ascii", "replace").decode().replace('"', "'")
    return Response(
        content=f["data"],
        media_type=f["content_type"],
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(f['name'])}"
            ),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/projects/{project_id}/files/{file_id}", status_code=204)
def delete(project_id: str, file_id: str, user: dict = Depends(current_user)) -> None:
    with uow(user["id"]) as ctx:
        files.delete_file(ctx, project_id, file_id)
