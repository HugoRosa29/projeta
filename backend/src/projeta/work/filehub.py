"""Cliente do FileHub (FileHubKit da Terracap): antivírus no envio e guarda no MinIO.

Só este módulo fala com o FileHub. Quem pode ver ou mexer em qual arquivo é decidido em
`files.py`; aqui não há regra de acesso. A APP-KEY vem do ambiente e nunca vai para log.

Contrato usado (coleção Postman do FileHubKit, prefixo /api, 60 req/min por IP):
- POST /api/upload/preload  {"base64": "data:<mime>;base64,..."} -> data.file_id
- GET  /api/file/{file_id}  -> conteúdo binário
- POST /api/upload/delete   {"file_id": ...} -> marca como expirado (não apaga do MinIO)

O GET não confere a pasta da chave nem a expiração: qualquer um com a APP-KEY e o ID baixa.
Por isso o ID do FileHub nunca chega ao navegador.
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass

import httpx

from ..errors import BadRequestError, UpstreamError
from ..settings import get_settings

logger = logging.getLogger(__name__)

_DOWN = "O serviço de arquivos (FileHub) não respondeu. Tente de novo em instantes."


@dataclass(frozen=True)
class Stored:
    file_id: str
    size: int


def enabled() -> bool:
    cfg = get_settings()
    return bool(cfg.filehub_url.strip() and cfg.filehub_app_key.strip())


def _url(path: str) -> str:
    return get_settings().filehub_url.rstrip("/") + path


def _headers(json: bool = True) -> dict[str, str]:
    h = {"APP-KEY": get_settings().filehub_app_key, "Accept": "application/json"}
    if json:
        h["Content-Type"] = "application/json"
    return h


def _require_enabled() -> None:
    if not enabled():
        raise UpstreamError(
            "Os arquivos ainda não foram configurados neste ambiente. "
            "Peça à equipe de TI para definir FILEHUB_URL e FILEHUB_APP_KEY."
        )


def _message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    msg = body.get("message") if isinstance(body, dict) else None
    return msg if isinstance(msg, str) else ""


def _call(method: str, path: str, **kwargs) -> httpx.Response:
    cfg = get_settings()
    fn = httpx.post if method == "POST" else httpx.get
    try:
        return fn(
            _url(path), timeout=cfg.filehub_timeout_s, verify=cfg.filehub_verify_ssl, **kwargs
        )
    except httpx.HTTPError as exc:
        # Sem corpo nem chave no log: só o tipo do erro.
        logger.warning("FileHub indisponível (%s)", type(exc).__name__)
        raise UpstreamError(_DOWN) from exc


def _common_failures(resp: httpx.Response) -> None:
    if resp.status_code == 429:
        logger.warning("FileHub limitou as requisições (HTTP 429)")
        raise UpstreamError(
            "O serviço de arquivos recebeu pedidos demais agora. Espere um minuto e tente de novo."
        )
    if resp.status_code >= 500:
        logger.warning("FileHub respondeu HTTP %s", resp.status_code)
        raise UpstreamError(
            "O serviço de arquivos (FileHub) está com problemas. Tente de novo em instantes."
        )


def upload(data: bytes, mime: str) -> Stored:
    """Manda o arquivo para o antivírus e, limpo, para o storage. Devolve o ID do FileHub."""
    _require_enabled()
    payload = {"base64": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}
    resp = _call("POST", "/api/upload/preload", json=payload, headers=_headers())
    _common_failures(resp)
    msg = _message(resp)
    if resp.status_code == 400:
        if "infect" in msg.lower():
            raise BadRequestError(
                "O antivírus encontrou ameaça neste arquivo e ele foi descartado. "
                "Verifique o arquivo na sua máquina antes de tentar de novo."
            )
        raise BadRequestError(
            "O arquivo passa do tamanho aceito pelo serviço de arquivos. Envie um arquivo menor."
        )
    if resp.status_code == 401:
        # O FileHub usa 401 tanto para chave errada quanto para tipo fora da lista da chave.
        logger.warning("FileHub recusou o envio (HTTP 401): chave inválida ou tipo não liberado")
        raise BadRequestError(
            "O serviço de arquivos recusou este tipo de arquivo. "
            "Envie em outro formato ou peça à TI para liberá-lo na chave do FileHub."
        )
    if not resp.is_success:
        logger.warning("FileHub respondeu HTTP %s no envio", resp.status_code)
        raise UpstreamError(_DOWN)
    try:
        body = resp.json()
        file_id = body["data"]["file_id"]
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("FileHub devolveu resposta de envio sem file_id")
        raise UpstreamError(_DOWN) from exc
    if not isinstance(file_id, str) or not file_id:
        raise UpstreamError(_DOWN)
    return Stored(file_id=file_id, size=len(data))


def download(file_id: str) -> bytes:
    _require_enabled()
    resp = _call("GET", f"/api/file/{file_id}", headers=_headers(json=False))
    _common_failures(resp)
    if resp.status_code == 404:
        logger.warning("FileHub não encontrou um arquivo registrado no PROJETA")
        raise UpstreamError(
            "O arquivo não foi encontrado no serviço de arquivos. "
            "Peça a quem enviou para enviá-lo de novo."
        )
    if not resp.is_success:
        logger.warning("FileHub respondeu HTTP %s no download", resp.status_code)
        raise UpstreamError(_DOWN)
    return resp.content


def expire(file_id: str) -> bool:
    """Marca o arquivo como expirado no FileHub. Falha não interrompe quem chama: o acesso já
    foi cortado no PROJETA (a linha sumiu), e o expirar é só higiene do lado de lá."""
    if not enabled():
        return False
    try:
        resp = _call("POST", "/api/upload/delete", json={"file_id": file_id}, headers=_headers())
    except UpstreamError:
        return False
    if not resp.is_success and resp.status_code != 404:
        logger.warning("FileHub respondeu HTTP %s ao expirar arquivo", resp.status_code)
        return False
    return True
