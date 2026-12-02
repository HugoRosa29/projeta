"""Arquivos do projeto no FileHub: quem lê, quem envia, quem exclui, o que é aceito, falhas do
FileHub e a mesma regra pela API HTTP."""

import httpx
import pytest
from fastapi.testclient import TestClient

from helpers import (
    FILEHUB_KEY,
    install_fake_filehub,
    install_fake_gia,
    join,
    make_project,
    make_team,
    make_user,
)
from projeta.api.app import app
from projeta.db import uow
from projeta.errors import BadRequestError, ForbiddenError, UpstreamError
from projeta.work import files, projects

PDF = b"%PDF-1.7\n" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
DOCX = b"PK\x03\x04" + b"0" * 64
NOBODY = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def fh(monkeypatch):
    return install_fake_filehub(monkeypatch)


@pytest.fixture
def cena():
    ana = make_user("Ana")  # Gestor, cria o projeto
    bia = make_user("Bia")  # membro do projeto
    caio = make_user("Caio")  # membro do projeto
    davi = make_user("Davi")  # do espaço, mas fora do projeto
    eva = make_user("Eva")  # fora do espaço
    ws = make_team(ana)
    for u in (bia, caio, davi):
        join(ana, ws, u, "member")
    pid = make_project(ana, ws, "Portal", members=(bia, caio))
    return {"ana": ana, "bia": bia, "caio": caio, "davi": davi, "eva": eva, "ws": ws, "pid": pid}


def test_membro_envia_e_equipe_lista_e_baixa(fh, cena):
    pid = cena["pid"]
    with uow(cena["bia"]["id"]) as ctx:
        f = files.add_file(ctx, pid, "Termo de abertura.pdf", PDF)
    assert f["name"] == "Termo de abertura.pdf"
    assert f["content_type"] == "application/pdf"
    assert f["size_bytes"] == len(PDF)
    assert f["can_delete"] is True
    assert "filehub_id" not in f  # o ID do FileHub não sai do servidor

    # Foi para o FileHub em data URI com o MIME, e com a chave no cabeçalho.
    call = fh.calls[0]
    assert call["url"].endswith("/api/upload/preload")
    assert call["json"]["base64"].startswith("data:application/pdf;base64,")
    assert call["headers"]["APP-KEY"] == FILEHUB_KEY

    with uow(cena["ana"]["id"]) as ctx:
        listed = files.list_files(ctx, pid)
        assert listed["enabled"] is True
        assert [x["name"] for x in listed["files"]] == ["Termo de abertura.pdf"]
        assert "filehub_id" not in listed["files"][0]
        got = files.open_file(ctx, pid, f["id"])
        assert got["data"] == PDF
        assert got["content_type"] == "application/pdf"
        acts = [a["kind"] for a in projects.get_project(ctx, pid)["activity"]]
        assert "project.file_added" in acts


def test_acesso_cruzado_e_inexistente_respondem_403(fh, cena):
    pid = cena["pid"]
    with uow(cena["bia"]["id"]) as ctx:
        f = files.add_file(ctx, pid, "a.pdf", PDF)
    for who in ("eva", "davi"):
        with uow(cena[who]["id"]) as ctx:
            for call in (
                lambda c=ctx: files.list_files(c, pid),
                lambda c=ctx: files.open_file(c, pid, f["id"]),
                lambda c=ctx: files.add_file(c, pid, "b.pdf", PDF),
                lambda c=ctx: files.delete_file(c, pid, f["id"]),
            ):
                with pytest.raises(ForbiddenError):
                    call()
    # Arquivo de um projeto pedido por outro projeto: 403, igual ao inexistente.
    outro = make_project(cena["ana"], cena["ws"], "Outro")
    with uow(cena["ana"]["id"]) as ctx:
        with pytest.raises(ForbiddenError):
            files.open_file(ctx, outro, f["id"])
        with pytest.raises(ForbiddenError):
            files.open_file(ctx, pid, NOBODY)
        with pytest.raises(ForbiddenError):
            files.open_file(ctx, pid, "nao-e-uuid")


def test_exclui_quem_enviou_ou_quem_gerencia(fh, cena):
    pid = cena["pid"]
    with uow(cena["bia"]["id"]) as ctx:
        f1 = files.add_file(ctx, pid, "da-bia.pdf", PDF)
        f2 = files.add_file(ctx, pid, "outro-da-bia.pdf", PDF)
    with uow(cena["caio"]["id"]) as ctx:
        listed = {x["id"]: x["can_delete"] for x in files.list_files(ctx, pid)["files"]}
        assert listed == {f1["id"]: False, f2["id"]: False}
        with pytest.raises(ForbiddenError):
            files.delete_file(ctx, pid, f1["id"])
    with uow(cena["bia"]["id"]) as ctx:
        files.delete_file(ctx, pid, f1["id"])
    with uow(cena["ana"]["id"]) as ctx:
        files.delete_file(ctx, pid, f2["id"])
        assert files.list_files(ctx, pid)["files"] == []
        acts = [a["kind"] for a in projects.get_project(ctx, pid)["activity"]]
        assert acts.count("project.file_removed") == 2
    # Expirado no FileHub e sem acesso pelo PROJETA.
    assert fh.expired == set(fh.objects)


def test_projeto_arquivado_le_mas_nao_recebe_arquivo(fh, cena):
    pid = cena["pid"]
    with uow(cena["bia"]["id"]) as ctx:
        f = files.add_file(ctx, pid, "a.pdf", PDF)
    with uow(cena["ana"]["id"]) as ctx:
        projects.update_project(ctx, pid, status="archived")
    with uow(cena["bia"]["id"]) as ctx:
        assert files.open_file(ctx, pid, f["id"])["data"] == PDF
        with pytest.raises(ForbiddenError):
            files.add_file(ctx, pid, "b.pdf", PDF)
        with pytest.raises(ForbiddenError):
            files.delete_file(ctx, pid, f["id"])


def test_tipo_decidido_pela_extensao_e_conferido_pelo_conteudo(fh, cena):
    pid = cena["pid"]
    with uow(cena["bia"]["id"]) as ctx:
        assert files.add_file(ctx, pid, "planilha.docx", DOCX)["content_type"].endswith(
            "wordprocessingml.document"
        )
        assert files.add_file(ctx, pid, "notas.txt", "olá".encode())["content_type"] == "text/plain"
        # .jpg que na verdade é PNG é servido como PNG.
        assert files.add_file(ctx, pid, "foto.jpg", PNG)["content_type"] == "image/png"
        for nome, dados in (
            ("virus.exe", b"MZ" + b"0" * 64),
            ("pagina.html", b"<html><script>alert(1)</script>"),
            ("desenho.svg", b"<svg onload=alert(1)/>"),
            ("falso.pdf", b"MZ" + b"0" * 64),  # executável renomeado
            ("falso.docx", PDF),
            ("binario.txt", b"abc\x00def"),
            ("sem-extensao", PDF),
            ("vazio.pdf", b""),
        ):
            with pytest.raises(BadRequestError):
                files.add_file(ctx, pid, nome, dados)
    assert len(fh.objects) == 3  # o recusado no PROJETA nem chega ao FileHub


def test_nome_sem_pasta_nem_controle_e_tamanho_maximo(fh, cena, monkeypatch):
    pid = cena["pid"]
    with uow(cena["bia"]["id"]) as ctx:
        f = files.add_file(ctx, pid, "C:\\Users\\bia\\..\\Ata\n  final .pdf", PDF)
        assert f["name"] == "Ata final .pdf"
        longo = files.add_file(ctx, pid, "x" * 400 + ".pdf", PDF)["name"]
        assert len(longo) == files.NAME_MAX and longo.endswith(".pdf")
        monkeypatch.setattr(files, "max_bytes", lambda: 100)
        with pytest.raises(BadRequestError, match="MB"):
            files.add_file(ctx, pid, "grande.pdf", PDF + b"0" * 100)


@pytest.mark.parametrize(
    ("status", "body", "err", "trecho"),
    [
        (
            400,
            {"result": False, "message": "O Arquivo verificado está infectado!"},
            BadRequestError,
            "antivírus",
        ),
        (
            400,
            {"status": False, "message": "Arquivo excede o tamanho máximo permitido."},
            BadRequestError,
            "tamanho",
        ),
        (
            401,
            {"status": False, "message": "Acesso não autorizado ou tipo de arquivo não permitido."},
            BadRequestError,
            "tipo",
        ),
        (429, {"message": "Too Many Attempts."}, UpstreamError, "pedidos demais"),
        (
            500,
            {"status": False, "message": "Erro interno ao armazenar o arquivo."},
            UpstreamError,
            "problemas",
        ),
        (200, {"result": True, "data": {}}, UpstreamError, "não respondeu"),
    ],
)
def test_recusas_do_filehub_viram_mensagens_claras(fh, cena, status, body, err, trecho):
    fh.reply = (status, body)
    with uow(cena["bia"]["id"]) as ctx:
        with pytest.raises(err, match=trecho):
            files.add_file(ctx, cena["pid"], "a.pdf", PDF)
        assert files.list_files(ctx, cena["pid"])["files"] == []


def test_filehub_fora_do_ar_e_nao_configurado(monkeypatch, cena):
    fh = install_fake_filehub(monkeypatch)
    fh.down = httpx.ConnectError("sem rota")
    with uow(cena["bia"]["id"]) as ctx, pytest.raises(UpstreamError, match="não respondeu"):
        files.add_file(ctx, cena["pid"], "a.pdf", PDF)

    install_fake_filehub(monkeypatch, configured=False)
    with uow(cena["bia"]["id"]) as ctx:
        assert files.list_files(ctx, cena["pid"])["enabled"] is False
        with pytest.raises(UpstreamError, match="FILEHUB_URL"):
            files.add_file(ctx, cena["pid"], "a.pdf", PDF)


def test_falha_ao_registrar_expira_o_que_ja_subiu(fh, cena, monkeypatch):
    def quebra(*_a, **_k):
        raise RuntimeError("falha simulada depois do envio")

    monkeypatch.setattr(files, "log_activity", quebra)
    with uow(cena["bia"]["id"]) as ctx, pytest.raises(RuntimeError):
        files.add_file(ctx, cena["pid"], "a.pdf", PDF)
    assert fh.objects and fh.expired == set(fh.objects)


def test_excluir_funciona_mesmo_com_filehub_fora(fh, cena):
    with uow(cena["bia"]["id"]) as ctx:
        f = files.add_file(ctx, cena["pid"], "a.pdf", PDF)
    fh.down = httpx.ConnectError("sem rota")
    with uow(cena["bia"]["id"]) as ctx:
        files.delete_file(ctx, cena["pid"], f["id"])
        assert files.list_files(ctx, cena["pid"])["files"] == []


def test_http_envia_baixa_exclui_e_terceira_conta(monkeypatch):
    gia = install_fake_gia(monkeypatch)
    install_fake_filehub(monkeypatch)
    h = {"X-Requested-With": "projeta-web"}

    def login(n: str) -> TestClient:
        gia.add(n, email=f"{n}@ex.com", name=n.title())
        c = TestClient(app, headers=h)
        r = c.post("/api/v1/auth/login", json={"matricula": n, "password": "senha-gia"})
        assert r.status_code == 200, r.text
        return c

    ana, eva = login("ana"), login("eva")
    ws = ana.get("/api/v1/me").json()["workspaces"][0]["id"]
    pid = ana.post("/api/v1/projects", json={"workspace_id": ws, "name": "Portal"}).json()["id"]
    url = f"/api/v1/projects/{pid}/files"

    r = ana.post(url, params={"name": "Relatório final.pdf"}, content=PDF)
    assert r.status_code == 201, r.text
    fid = r.json()["id"]

    r = ana.get(f"{url}/{fid}")
    assert r.status_code == 200
    assert r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment;")
    assert "filename*=UTF-8''Relat%C3%B3rio%20final.pdf" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"

    assert eva.get(url).status_code == 403
    assert eva.get(f"{url}/{fid}").status_code == 403
    assert eva.post(url, params={"name": "x.pdf"}, content=PDF).status_code == 403
    assert eva.delete(f"{url}/{fid}").status_code == 403

    # Sem o cabeçalho anti-CSRF, envio é recusado antes de chegar ao serviço.
    assert TestClient(app).post(url, params={"name": "x.pdf"}, content=PDF).status_code == 403

    assert ana.delete(f"{url}/{fid}").status_code == 204
    assert ana.get(url).json()["files"] == []
