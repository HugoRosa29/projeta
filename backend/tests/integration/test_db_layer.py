"""Camada de banco (db.py): o que o resto do código assume do MySQL.

Cada teste aqui fixa uma convenção do módulo `projeta.db`; se uma quebrar, o SQL dos serviços
passa a se comportar diferente do que foi escrito.
"""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from helpers import NOBODY, make_team, make_user
from projeta import db
from projeta.db import BOOL_COLUMNS, DatabaseError, Jsonb, uow
from projeta.identity.units import unit_for_allotment


def test_colunas_booleanas_conferem_com_o_esquema():
    """TINYINT(1) não se distingue de um número pelo driver: a lista tem de espelhar o esquema."""
    with uow(NOBODY) as ctx:
        rows = ctx.all(
            "SELECT DISTINCT column_name AS c FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND column_type = 'tinyint(1)'"
        )
        any_col = {
            r["c"]
            for r in ctx.all(
                "SELECT DISTINCT column_name AS c FROM information_schema.columns "
                "WHERE table_schema = DATABASE()"
            )
        }
    booleans = {r["c"] for r in rows}
    assert booleans <= BOOL_COLUMNS, (
        f"coluna booleana fora de BOOL_COLUMNS: {booleans - BOOL_COLUMNS}"
    )
    # O que está na lista e existe como coluna tem de ser booleano (o resto são apelidos de SQL).
    assert (BOOL_COLUMNS & any_col) <= booleans


def test_booleano_volta_como_bool_e_instante_volta_em_utc():
    user = make_user("camada")
    with uow(user["id"]) as ctx:
        ws = make_team(user)
        row = ctx.one(
            "SELECT notify_inapp, created_at FROM workspace_members WHERE workspace_id=%s", (ws,)
        )
    assert row["notify_inapp"] is True
    assert row["created_at"].tzinfo is UTC


def test_instante_com_fuso_e_gravado_como_o_mesmo_instante():
    user = make_user("fuso")
    brasilia = timezone(timedelta(hours=-3))
    instante = datetime(2026, 12, 1, 9, 30, tzinfo=brasilia)
    with uow(user["id"]) as ctx:
        ws = make_team(user)
        ctx.run("UPDATE workspace_members SET created_at=%s WHERE workspace_id=%s", (instante, ws))
        lido = ctx.one("SELECT created_at FROM workspace_members WHERE workspace_id=%s", (ws,))
    assert lido["created_at"] == instante
    assert lido["created_at"].hour == 12  # 09:30 em UTC-3 são 12:30 em UTC


def test_json_vai_e_volta_como_dict_e_lista():
    user = make_user("json")
    with uow(user["id"]) as ctx:
        ws = make_team(user)
        ctx.run(
            "INSERT INTO activity(workspace_id, actor_id, kind, data) VALUES (%s,%s,'t',%s)",
            (ws, user["id"], Jsonb({"a": [1, 2], "b": "ç"})),
        )
        row = ctx.one("SELECT data FROM activity WHERE workspace_id=%s AND kind='t'", (ws,))
    assert row["data"] == {"a": [1, 2], "b": "ç"}


def test_lista_vira_in_e_lista_vazia_nao_casa_nada():
    user = make_user("lista")
    with uow(user["id"]) as ctx:
        ws = make_team(user)
        assert ctx.all("SELECT id FROM workspaces WHERE id IN %s", ([ws],))[0]["id"] == ws
        assert ctx.all("SELECT id FROM workspaces WHERE id IN %s", ([],)) == []
        assert ctx.all("SELECT id FROM workspaces WHERE id IN %(ids)s", {"ids": (ws, "x")})


def test_insert_returning_gera_o_id_e_devolve_a_linha():
    user = make_user("ret")
    with uow(user["id"]) as ctx:
        row = ctx.one(
            "INSERT INTO workspaces(name, kind, created_by) VALUES (%s,'team',%s) RETURNING *",
            ("Equipe RETURNING", user["id"]),
        )
        assert row["name"] == "Equipe RETURNING" and len(row["id"]) == 36
        by_name = ctx.one(
            "INSERT INTO workspaces(name, kind, created_by) VALUES (%(n)s,'team',%(u)s) "
            "RETURNING id, name",
            {"n": "Equipe nomeada", "u": user["id"]},
        )
        assert by_name["name"] == "Equipe nomeada" and len(by_name["id"]) == 36


def test_update_returning_relê_pela_chave_e_recusa_where_que_o_set_muda():
    user = make_user("upd")
    with uow(user["id"]) as ctx:
        ws = make_team(user)
        row = ctx.one("UPDATE workspaces SET name=%s WHERE id=%s RETURNING id, name", ("Novo", ws))
        assert row == {"id": ws, "name": "Novo"}
        with pytest.raises(ValueError, match=r"UPDATE \.\.\. RETURNING"):
            ctx.one("UPDATE workspaces SET name=%s WHERE name=%s RETURNING id", ("A", "Novo"))


def test_savepoint_desfaz_so_o_bloco():
    user = make_user("sp")
    with uow(user["id"]) as ctx:
        ws = make_team(user)
        with pytest.raises(DatabaseError), ctx.conn.transaction():
            ctx.run("UPDATE workspaces SET name='no savepoint' WHERE id=%s", (ws,))
            ctx.run("SELECT * FROM tabela_que_nao_existe")
        nome = ctx.one("SELECT name FROM workspaces WHERE id=%s", (ws,))["name"]
    assert nome != "no savepoint"


def test_migracoes_ja_aplicadas_nao_rodam_de_novo():
    with db.transaction() as conn:
        assert db.run_migrations(conn) == []


def test_lotacao_vira_sigla_sem_depender_de_caixa_nem_acento():
    with uow(NOBODY) as ctx:
        assert unit_for_allotment(ctx, "dirau") == "DIRAU"
        assert unit_for_allotment(ctx, "COINT/COTIN/DIRAU") == "DIRAU"
        assert unit_for_allotment(ctx, "DIRAU - DIVISÃO DE ALGO") == "DIRAU"
        assert unit_for_allotment(ctx, "Lotação inexistente xyz") is None
        assert unit_for_allotment(ctx, "") is None


def test_separa_comandos_do_script_ignorando_comentarios():
    script = "-- só comentário\nCREATE TABLE a (x INT);\n\n-- outro\nINSERT INTO a VALUES (1);\n"
    assert db.split_statements(script) == ["CREATE TABLE a (x INT)", "INSERT INTO a VALUES (1)"]
