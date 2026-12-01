"""Pastas de projetos: o setor agrupa os próprios projetos e os recebidos; só organiza, não muda
acesso."""

import pytest

from helpers import join, make_project, make_team, make_user
from projeta.db import uow
from projeta.errors import BadRequestError, ForbiddenError
from projeta.identity import workspaces
from projeta.work import folders, formal, org, projects


@pytest.fixture
def setup():
    gp, gerente, membro = make_user("gp"), make_user("gerente"), make_user("membro")
    ws = make_team(gp)
    join(gp, ws, gerente, "manager")
    join(gp, ws, membro, "member")
    pid = make_project(gp, ws, "Portal", members=(membro,))
    outro = make_project(gp, ws, "ERP")
    return {"gp": gp, "gerente": gerente, "membro": membro, "ws": ws, "pid": pid, "outro": outro}


def _folder_of(user: dict, ws: str) -> dict[str, str | None]:
    with uow(user["id"]) as ctx:
        return {r["name"]: r["folder_id"] for r in formal.portfolio(ctx, ws)}


def test_criar_pasta_e_guardar_projeto_aparece_no_portfolio(setup):
    s = setup
    with uow(s["gp"]["id"]) as ctx:
        f = folders.create_folder(ctx, s["ws"], "  Atendimento   ao cliente ")
        assert (f["name"], f["project_count"]) == ("Atendimento ao cliente", 0)
        folders.set_project_folder(ctx, s["pid"], f["id"])
        listed = folders.list_folders(ctx, s["ws"])
        assert listed["can_manage"] is True
        assert [(x["name"], x["project_count"]) for x in listed["folders"]] == [
            ("Atendimento ao cliente", 1)
        ]
    assert _folder_of(s["gp"], s["ws"]) == {"ERP": None, "Portal": f["id"]}
    # A tela de projetos usa a lista de projetos: a pasta vem nela também.
    with uow(s["gp"]["id"]) as ctx:
        assert {p["name"]: p["folder_id"] for p in projects.list_projects(ctx, s["ws"])} == {
            "ERP": None,
            "Portal": f["id"],
        }
    # Qualquer membro lê a organização (dos projetos que vê), mesmo sem poder mexer nela.
    assert _folder_of(s["membro"], s["ws"]) == {"Portal": f["id"]}
    with uow(s["membro"]["id"]) as ctx:
        assert folders.list_folders(ctx, s["ws"])["can_manage"] is False


def test_excluir_pasta_devolve_os_projetos_sem_apagar(setup):
    s = setup
    with uow(s["gp"]["id"]) as ctx:
        f = folders.create_folder(ctx, s["ws"], "ERP")
        folders.set_project_folder(ctx, s["outro"], f["id"])
        folders.delete_folder(ctx, f["id"])
    assert _folder_of(s["gp"], s["ws"]) == {"ERP": None, "Portal": None}


def test_nome_valido_e_unico_no_espaco(setup):
    s = setup
    with uow(s["gp"]["id"]) as ctx:
        a = folders.create_folder(ctx, s["ws"], "ERP")
        b = folders.create_folder(ctx, s["ws"], "Imóveis")
        with pytest.raises(BadRequestError):
            folders.create_folder(ctx, s["ws"], "erp")
        with pytest.raises(BadRequestError):
            folders.rename_folder(ctx, b["id"], "ERP")
        with pytest.raises(BadRequestError):
            folders.create_folder(ctx, s["ws"], "   ")
        with pytest.raises(BadRequestError):
            folders.create_folder(ctx, s["ws"], "x" * 61)
        # Renomear para o próprio nome (outra grafia) não conflita consigo mesma.
        assert folders.rename_folder(ctx, a["id"], "Erp")["name"] == "Erp"


def test_organizar_exige_gerir_projetos_no_espaco(setup):
    s = setup
    with uow(s["gp"]["id"]) as ctx:
        f = folders.create_folder(ctx, s["ws"], "ERP")
    # Gerente organiza o setor (inclusive projeto do qual não participa, se o vê).
    with uow(s["gerente"]["id"]) as ctx:
        folders.create_folder(ctx, s["ws"], "Imóveis")
        with pytest.raises(ForbiddenError):  # não vê o projeto: sem vínculo nem "ver todos"
            folders.set_project_folder(ctx, s["outro"], f["id"])
    # Membro vê o projeto, mas não organiza.
    with uow(s["membro"]["id"]) as ctx:
        with pytest.raises(ForbiddenError):
            folders.create_folder(ctx, s["ws"], "Outra")
        with pytest.raises(ForbiddenError):
            folders.rename_folder(ctx, f["id"], "Outra")
        with pytest.raises(ForbiddenError):
            folders.delete_folder(ctx, f["id"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, s["pid"], f["id"])


def test_acesso_cruzado_entre_espacos(setup):
    s = setup
    estranho = make_user("estranho")
    ws2 = make_team(estranho, "Outro setor")
    pid2 = make_project(estranho, ws2, "Alheio")
    with uow(s["gp"]["id"]) as ctx:
        f = folders.create_folder(ctx, s["ws"], "ERP")
    with uow(estranho["id"]) as ctx:
        f2 = folders.create_folder(ctx, ws2, "Deles")
        # Quem é de fora não lê, não mexe e não usa a pasta de outro espaço.
        with pytest.raises(ForbiddenError):
            folders.list_folders(ctx, s["ws"])
        with pytest.raises(ForbiddenError):
            folders.rename_folder(ctx, f["id"], "Minha")
        with pytest.raises(ForbiddenError):
            folders.delete_folder(ctx, f["id"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, pid2, f["id"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, s["pid"], f2["id"])
    # Nem o Gestor põe projeto do próprio espaço em pasta de outro.
    with uow(s["gp"]["id"]) as ctx:
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, s["pid"], f2["id"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, s["pid"], "nao-e-uuid")


# --- projetos recebidos pelo organograma -------------------------------------------------


def _unit_ws(user: dict) -> str:
    with uow(user["id"]) as ctx:
        return next(w["id"] for w in workspaces.list_my_workspaces(ctx) if w["kind"] == "team")


@pytest.fixture
def received():
    """DISID compartilha "Portal DISID" com a COTIN. Titulares (migração 019) são os Gestores."""
    disid = make_user("disid1", allotment="DISID", full_name="Romildo Ribeiro dos Santos")
    cotin = make_user("cotin1", allotment="COTIN", full_name="Júlio Cézar Schettini Henriques")
    cotin_ger = make_user("cotin2", allotment="COTIN")
    cotin_leitor = make_user("cotin3", allotment="COTIN")
    t = {"disid": disid, "cotin": cotin, "cotin_ger": cotin_ger, "cotin_leitor": cotin_leitor}
    t["ws_disid"], t["ws_cotin"] = _unit_ws(disid), _unit_ws(cotin)
    with uow(cotin["id"]) as ctx:
        workspaces.set_member_role(ctx, t["ws_cotin"], cotin_leitor["id"], "viewer")
    t["pid"] = make_project(disid, t["ws_disid"], "Portal DISID")
    with uow(disid["id"]) as ctx:
        org.share_up(ctx, t["ws_disid"], t["pid"])
    return t


def test_quem_recebeu_guarda_o_projeto_numa_pasta_propria(received):
    t = received
    with uow(t["disid"]["id"]) as ctx:
        dona = folders.create_folder(ctx, t["ws_disid"], "Sites")
        folders.set_project_folder(ctx, t["pid"], dona["id"])
    with uow(t["cotin_ger"]["id"]) as ctx:  # Gerente: gere projetos e vê os recebidos
        f = folders.create_folder(ctx, t["ws_cotin"], "ERP")
        assert folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"]) == {
            "project_id": t["pid"],
            "folder_id": f["id"],
        }
        assert [
            x["project_count"] for x in folders.list_folders(ctx, t["ws_cotin"])["folders"]
        ] == [1]
        assert {p["id"]: p["folder_id"] for p in projects.list_projects(ctx, t["ws_cotin"])} == {
            t["pid"]: f["id"]
        }
    # Cada espaço vê só a própria organização; a do dono não mudou.
    assert _folder_of(t["cotin"], t["ws_cotin"]) == {"Portal DISID": f["id"]}
    assert _folder_of(t["disid"], t["ws_disid"]) == {"Portal DISID": dona["id"]}
    # Organizar o recebido não escreve no histórico do projeto (o dono não vê a pasta alheia).
    with uow(t["disid"]["id"]) as ctx:
        kinds = [a["kind"] for a in projects.get_project(ctx, t["pid"])["activity"]]
    assert kinds.count("project.folder_set") == 1
    # Tirar da pasta devolve o projeto ao bloco da área.
    with uow(t["cotin"]["id"]) as ctx:
        folders.set_project_folder(ctx, t["pid"], None, t["ws_cotin"])
    assert _folder_of(t["cotin"], t["ws_cotin"]) == {"Portal DISID": None}


def test_excluir_pasta_ou_desfazer_compartilhamento_tira_o_recebido_da_pasta(received):
    t = received
    with uow(t["cotin"]["id"]) as ctx:
        f = folders.create_folder(ctx, t["ws_cotin"], "ERP")
        folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"])
    with uow(t["disid"]["id"]) as ctx:
        org.unshare_up(ctx, t["ws_disid"], t["pid"])
    with uow(t["cotin"]["id"]) as ctx:
        # Não aparece mais na COTIN, então também não conta na pasta.
        assert folders.list_folders(ctx, t["ws_cotin"])["folders"][0]["project_count"] == 0
        with pytest.raises(ForbiddenError):  # e não se organiza o que não chegou
            folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"])
    with uow(t["disid"]["id"]) as ctx:
        org.share_up(ctx, t["ws_disid"], t["pid"])
    assert _folder_of(t["cotin"], t["ws_cotin"]) == {"Portal DISID": f["id"]}
    with uow(t["cotin"]["id"]) as ctx:
        folders.delete_folder(ctx, f["id"])
    assert _folder_of(t["cotin"], t["ws_cotin"]) == {"Portal DISID": None}


def test_organizar_recebido_exige_gerir_e_ver_recebidos_no_espaco(received):
    t = received
    with uow(t["cotin"]["id"]) as ctx:
        f = folders.create_folder(ctx, t["ws_cotin"], "ERP")
    # Leitor da COTIN: não gere projetos nem vê os recebidos.
    with uow(t["cotin_leitor"]["id"]) as ctx, pytest.raises(ForbiddenError):
        folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"])
    # Gerente sem `org.view_shared` (o Gestor tirou da matriz) não organiza o que não vê.
    with uow(t["cotin"]["id"]) as ctx:
        cur = workspaces.get_permissions(ctx, t["ws_cotin"])["permissions"]
        manager = [x for x in cur["manager"] if x != "org.view_shared"]
        workspaces.set_permissions(ctx, t["ws_cotin"], {**cur, "manager": manager})
    with uow(t["cotin_ger"]["id"]) as ctx, pytest.raises(ForbiddenError):
        folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"])


def test_acesso_cruzado_com_projeto_recebido(received):
    t = received
    with uow(t["cotin"]["id"]) as ctx:
        f = folders.create_folder(ctx, t["ws_cotin"], "ERP")
    nao_compartilhado = make_project(t["disid"], t["ws_disid"], "Interno DISID")
    with uow(t["disid"]["id"]) as ctx:
        f_disid = folders.create_folder(ctx, t["ws_disid"], "Sites")
        # O dono não usa a pasta de quem recebeu, nem mexe na organização dele.
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, t["pid"], f["id"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"])
    with uow(t["cotin"]["id"]) as ctx:
        # Projeto que não foi compartilhado: 403, como se não existisse.
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, nao_compartilhado, f["id"], t["ws_cotin"])
        # Recebido só em leitura: a pasta do dono continua fora de alcance.
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, t["pid"], f_disid["id"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, t["pid"], f_disid["id"], t["ws_cotin"])
        with pytest.raises(ForbiddenError):
            folders.set_project_folder(ctx, t["pid"], f["id"], "nao-e-uuid")
    # Quem é de fora da COTIN não organiza no espaço dela.
    estranho = make_user("estranho")
    with uow(estranho["id"]) as ctx, pytest.raises(ForbiddenError):
        folders.set_project_folder(ctx, t["pid"], f["id"], t["ws_cotin"])
