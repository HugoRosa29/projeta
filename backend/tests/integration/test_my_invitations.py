"""Central de notificações: a pessoa vê, aceita e recusa só os convites do próprio e-mail."""

import pytest

from helpers import make_team, make_user
from projeta.db import uow
from projeta.errors import BadRequestError, ForbiddenError
from projeta.identity import workspaces


def _invite(owner: dict, ws: str, email: str, role: str = "member") -> str:
    with uow(owner["id"]) as ctx:
        return workspaces.create_invitation(ctx, ws, email, role)["id"]


def test_lista_aceita_e_some_da_lista():
    gestor, ana = make_user("gestor"), make_user("ana")
    ws = make_team(gestor, "Divisão X")
    inv = _invite(gestor, ws, ana["email"])
    with uow(ana["id"]) as ctx:
        mine = workspaces.list_my_invitations(ctx, ana)
        assert [(i["id"], i["workspace_name"]) for i in mine] == [(inv, "Divisão X")]
        assert workspaces.accept_my_invitation(ctx, ana, inv) == {"workspace_id": ws}
        assert workspaces.list_my_invitations(ctx, ana) == []
        assert ws in {w["id"] for w in workspaces.list_my_workspaces(ctx)}


def test_recusar_remove_o_convite():
    gestor, ana = make_user("gestor"), make_user("ana")
    ws = make_team(gestor)
    inv = _invite(gestor, ws, ana["email"])
    with uow(ana["id"]) as ctx:
        workspaces.decline_my_invitation(ctx, ana, inv)
        assert workspaces.list_my_invitations(ctx, ana) == []
    with uow(ana["id"]) as ctx, pytest.raises(ForbiddenError):
        workspaces.accept_my_invitation(ctx, ana, inv)


def test_acesso_cruzado_convite_de_outra_pessoa():
    gestor, ana, bruno = make_user("gestor"), make_user("ana"), make_user("bruno")
    ws = make_team(gestor)
    inv = _invite(gestor, ws, ana["email"])
    with uow(bruno["id"]) as ctx:
        assert workspaces.list_my_invitations(ctx, bruno) == []
        with pytest.raises(ForbiddenError):
            workspaces.accept_my_invitation(ctx, bruno, inv)
        with pytest.raises(ForbiddenError):
            workspaces.decline_my_invitation(ctx, bruno, inv)
        with pytest.raises(ForbiddenError):  # ID inexistente responde igual
            workspaces.accept_my_invitation(ctx, bruno, "00000000-0000-0000-0000-000000000000")


def _invite_mat(owner: dict, ws: str, matricula: str) -> str:
    with uow(owner["id"]) as ctx:
        return workspaces.create_invitation(ctx, ws, None, "member", matricula)["id"]


def test_convite_por_matricula_vale_para_quem_ja_tem_conta():
    gestor, ana = make_user("gestor"), make_user("ana")
    ws = make_team(gestor)
    inv = _invite_mat(gestor, ws, " ana ")  # normaliza caixa e espaços
    with uow(gestor["id"]) as ctx:
        row = workspaces.list_invitations(ctx, ws)[0]
        assert (row["email"], row["matricula"]) == (None, "ANA")
    with uow(ana["id"]) as ctx:
        assert [i["id"] for i in workspaces.list_my_invitations(ctx, ana)] == [inv]
        workspaces.accept_my_invitation(ctx, ana, inv)
        assert ws in {w["id"] for w in workspaces.list_my_workspaces(ctx)}


def test_convite_por_matricula_espera_o_primeiro_login():
    gestor = make_user("gestor")
    ws = make_team(gestor)
    inv = _invite_mat(gestor, ws, "NOVATO")
    novato = make_user("novato")
    with uow(novato["id"]) as ctx:
        assert [i["id"] for i in workspaces.list_my_invitations(ctx, novato)] == [inv]


def test_convite_por_matricula_acesso_cruzado_e_entrada_invalida():
    gestor, bruno = make_user("gestor"), make_user("bruno")
    make_user("ana")
    ws = make_team(gestor)
    inv = _invite_mat(gestor, ws, "ANA")
    with uow(bruno["id"]) as ctx:
        assert workspaces.list_my_invitations(ctx, bruno) == []
        with pytest.raises(ForbiddenError):
            workspaces.accept_my_invitation(ctx, bruno, inv)
    with uow(gestor["id"]) as ctx:
        for email, mat in (("a@ex.com", "ANA"), (None, None), (None, "x y!")):
            with pytest.raises(BadRequestError):
                workspaces.create_invitation(ctx, ws, email, "member", mat)
