"""Organização: espaços das unidades no organograma e compartilhamento de projetos para cima.

Regras (ADR 0004):
- O espaço oficial de uma unidade é o da lotação (vínculo vindo do GIA, `workspaces.org_unit`).
- O Gestor do espaço dono compartilha um projeto com a unidade imediatamente acima.
- Quem recebeu decide se repassa ao nível seguinte: o Gestor da unidade que recebeu repassa
  à unidade acima dela. Assim a COTIN decide o que a COINT e a PRESIDÊNCIA veem de DISID.
- Desfazer num nível desfaz também tudo o que foi repassado daquele nível para cima.
- Quem vê na unidade que recebeu: Gestor e perfis com `org.view_shared`. Sempre só leitura.
- Compartilhamento direto (ADR 0008): o Gestor do espaço dono também compartilha com qualquer
  unidade, fora da hierarquia. Só o dono decide: quem recebe assim não repassa adiante. Cada
  caminho (`kind` 'up' ou 'direct') se desfaz separado.
- Objetivos de OKR (com seus KRs) sobem pela mesma regra dos projetos: um nível por vez,
  repassáveis, recolhimento em cascata, só leitura e visíveis conforme `org.view_shared`.
"""

from __future__ import annotations

from ..db import Ctx
from ..errors import BadRequestError, ForbiddenError
from ..identity.access import VISIBLE_PROJECT, is_uuid, membership
from ..identity.policy import assert_can
from .activity import log_activity


def _unit_of(ctx: Ctx, workspace_id: str) -> str | None:
    row = ctx.one("SELECT org_unit FROM workspaces WHERE id=%s", (workspace_id,))
    return row["org_unit"] if row else None


def _chain(ctx: Ctx, unit: str) -> list[dict]:
    """A unidade e suas superiores, de baixo para cima."""
    return ctx.all(
        """WITH RECURSIVE up AS (
             SELECT sigla, label, parent, 0 AS depth FROM org_units WHERE sigla = %s
             UNION ALL
             SELECT u.sigla, u.label, u.parent, up.depth + 1 FROM org_units u
             JOIN up ON u.sigla = up.parent)
           SELECT up.sigla, up.label, w.name AS workspace_name, (w.id IS NOT NULL) AS has_space
           FROM up LEFT JOIN workspaces w ON w.org_unit = up.sigla ORDER BY depth""",
        (unit,),
    )


def _parent(ctx: Ctx, unit: str) -> str | None:
    row = ctx.one("SELECT parent FROM org_units WHERE sigla=%s", (unit,))
    return row["parent"] if row else None


def org_view(ctx: Ctx, workspace_id: str) -> dict:
    """O que este espaço é no organograma, o que ele compartilha para cima e o que recebeu."""
    me = membership(ctx, workspace_id)
    unit = _unit_of(ctx, workspace_id)
    if not unit:
        return {
            "unit": None,
            "chain": [],
            "parent": None,
            "own": [],
            "received": [],
            "children": [],
            "units": [],
            "tree": [],
            "own_objectives": [],
            "received_objectives": [],
            "can_share": False,
        }
    parent = _parent(ctx, unit)
    can_share = me.can("workspace.manage")
    params = {"ws": workspace_id, "uid": ctx.user_id, "unit": unit, "parent": parent}
    own = ctx.all(
        f"""SELECT p.id, p.name, p.status,
              EXISTS (SELECT 1 FROM project_shares s WHERE s.project_id = p.id
                      AND s.unit = %(parent)s AND s.kind = 'up') AS shared_up,
              (SELECT JSON_ARRAYAGG(s.unit) FROM project_shares s WHERE s.project_id = p.id
                    AND s.kind = 'direct') AS direct
            FROM projects p WHERE p.workspace_id = %(ws)s AND p.status = 'active'
              AND {VISIBLE_PROJECT}
            ORDER BY p.name""",
        params,
    )
    for r in own:  # JSON_ARRAYAGG não ordena
        r["direct"] = sorted(r["direct"] or [])
    received = []
    if me.can("org.view_shared"):
        received = ctx.all(
            """SELECT p.id, p.name, ow.name AS origin_workspace, ow.org_unit AS origin_unit,
                 MAX(s.kind = 'up') AS can_repass,
                 EXISTS (SELECT 1 FROM project_shares s2 WHERE s2.project_id = p.id
                         AND s2.unit = %(parent)s AND s2.kind = 'up') AS shared_up
               FROM project_shares s JOIN projects p ON p.id = s.project_id
               JOIN workspaces ow ON ow.id = p.workspace_id
               WHERE s.unit = %(unit)s AND p.status = 'active'
               GROUP BY p.id, p.name, ow.name, ow.org_unit
               ORDER BY ow.org_unit, p.name""",
            params,
        )
    own_objectives = ctx.all(
        """SELECT o.id, o.title, o.period,
              EXISTS (SELECT 1 FROM objective_shares s WHERE s.objective_id = o.id
                      AND s.unit = %(parent)s) AS shared_up
            FROM objectives o WHERE o.workspace_id = %(ws)s
            ORDER BY o.period DESC, o.position, o.created_at""",
        params,
    )
    received_objectives = []
    if me.can("org.view_shared"):
        received_objectives = ctx.all(
            """SELECT o.id, o.title, o.period, ow.name AS origin_workspace,
                 ow.org_unit AS origin_unit,
                 EXISTS (SELECT 1 FROM objective_shares s2 WHERE s2.objective_id = o.id
                         AND s2.unit = %(parent)s) AS shared_up
               FROM objective_shares s JOIN objectives o ON o.id = s.objective_id
               JOIN workspaces ow ON ow.id = o.workspace_id
               WHERE s.unit = %(unit)s
               ORDER BY o.period DESC, ow.org_unit, o.title""",
            params,
        )
    children = ctx.all(
        """SELECT u.sigla, u.label, w.name AS workspace_name, (w.id IS NOT NULL) AS has_space
           FROM org_units u LEFT JOIN workspaces w ON w.org_unit = u.sigla
           WHERE u.parent = %(unit)s ORDER BY u.sigla""",
        params,
    )
    # Destinos do compartilhamento direto: todo o organograma, menos a própria unidade e a de
    # cima (para ela existe o caminho normal, que pode ser repassado).
    units = ctx.all(
        "SELECT sigla, label FROM org_units WHERE sigla <> %(unit)s "
        "AND NOT (sigla <=> %(parent)s) ORDER BY sigla",
        params,
    )
    # O organograma inteiro, para o desenho em Configurações: cada unidade aponta para a de cima.
    tree = ctx.all(
        """SELECT u.sigla, u.label, u.parent, (w.id IS NOT NULL) AS has_space
           FROM org_units u LEFT JOIN workspaces w ON w.org_unit = u.sigla
           ORDER BY u.sigla"""
    )
    return {
        "unit": unit,
        "units": units,
        "tree": tree,
        "chain": _chain(ctx, unit),
        "parent": parent,
        "own": own,
        "received": received,
        "children": children,
        "own_objectives": own_objectives,
        "received_objectives": received_objectives,
        "can_share": can_share,
    }


def _gestor_unit(ctx: Ctx, workspace_id: str) -> tuple[str, str]:
    """(unidade do espaço, unidade acima). Só o Gestor de um espaço de unidade compartilha."""
    assert_can(membership(ctx, workspace_id), "workspace.manage")
    unit = _unit_of(ctx, workspace_id)
    if not unit:
        raise BadRequestError(
            "Este espaço não é o espaço de uma unidade do organograma. "
            "Compartilhe a partir do espaço da sua lotação."
        )
    parent = _parent(ctx, unit)
    if not parent:
        raise BadRequestError("Esta unidade é o topo do organograma: não há a quem compartilhar.")
    return unit, parent


def _holds(ctx: Ctx, workspace_id: str, unit: str, project_id: str) -> bool:
    """O espaço é dono do projeto ou a unidade dele recebeu o projeto pela hierarquia.

    Recebido por compartilhamento direto não conta: esse não se repassa.
    """
    return bool(
        ctx.one(
            "SELECT 1 AS x FROM projects p WHERE p.id = %s AND (p.workspace_id = %s OR EXISTS "
            "(SELECT 1 FROM project_shares s WHERE s.project_id = p.id AND s.unit = %s "
            "AND s.kind = 'up'))",
            (project_id, workspace_id, unit),
        )
    )


def share_up(ctx: Ctx, workspace_id: str, project_id: str) -> None:
    unit, parent = _gestor_unit(ctx, workspace_id)
    if not is_uuid(project_id) or not _holds(ctx, workspace_id, unit, project_id):
        raise ForbiddenError()
    ctx.run(
        "INSERT INTO project_shares(project_id, unit, from_unit, shared_by) VALUES (%s,%s,%s,%s) "
        "ON DUPLICATE KEY UPDATE project_shares.project_id = project_shares.project_id",
        (project_id, parent, unit, ctx.user_id),
    )
    log_activity(ctx, _owner(ctx, project_id), "project.shared", project_id, data={"unit": parent})


def unshare_up(ctx: Ctx, workspace_id: str, project_id: str) -> None:
    """Desfaz o compartilhamento deste nível e tudo o que foi repassado acima dele."""
    unit, _parent_unit = _gestor_unit(ctx, workspace_id)
    if not is_uuid(project_id) or not _holds(ctx, workspace_id, unit, project_id):
        raise ForbiddenError()
    above = [u["sigla"] for u in _chain(ctx, unit)[1:]]
    ctx.run(
        "DELETE FROM project_shares WHERE project_id = %s AND unit IN %s AND kind = 'up'",
        (project_id, above),
    )
    log_activity(ctx, _owner(ctx, project_id), "project.unshared", project_id, data={"unit": unit})


def share_all_up(ctx: Ctx, workspace_id: str) -> int:
    """Compartilha com a unidade acima todos os projetos ativos do espaço (não os recebidos)."""
    unit, parent = _gestor_unit(ctx, workspace_id)
    # Só os que ainda não estavam compartilhados (a chave é projeto + unidade + tipo): o log e a
    # contagem são dos novos. O MySQL não devolve as linhas inseridas, então elas vêm antes.
    rows = ctx.all(
        "SELECT p.id AS project_id FROM projects p WHERE p.workspace_id = %s AND p.status = 'active' "
        "AND NOT EXISTS (SELECT 1 FROM project_shares s WHERE s.project_id = p.id "
        "  AND s.unit = %s AND s.kind = 'up')",
        (workspace_id, parent),
    )
    if rows:
        ctx.run(
            "INSERT INTO project_shares(project_id, unit, from_unit, shared_by) "
            "SELECT p.id, %s, %s, %s FROM projects p WHERE p.id IN %s",
            (parent, unit, ctx.user_id, [r["project_id"] for r in rows]),
        )
    for r in rows:
        log_activity(
            ctx, workspace_id, "project.shared", str(r["project_id"]), data={"unit": parent}
        )
    return len(rows)


def _direct_target(ctx: Ctx, workspace_id: str, project_id: str, target: str) -> str:
    """Valida o compartilhamento direto e devolve a unidade do espaço dono.

    Só o Gestor do espaço dono, só projeto do próprio espaço (recebido não se compartilha) e só
    para uma unidade do organograma que não seja a própria nem a de cima.
    """
    assert_can(membership(ctx, workspace_id), "workspace.manage")
    unit = _unit_of(ctx, workspace_id)
    if not unit:
        raise BadRequestError(
            "Este espaço não é o espaço de uma unidade do organograma. "
            "Compartilhe a partir do espaço da sua lotação."
        )
    owned = is_uuid(project_id) and ctx.one(
        "SELECT 1 AS x FROM projects WHERE id = %s AND workspace_id = %s",
        (project_id, workspace_id),
    )
    if not owned:
        raise ForbiddenError()
    if not ctx.one("SELECT 1 AS x FROM org_units WHERE sigla = %s", (target,)):
        raise BadRequestError("Setor não encontrado no organograma. Escolha um setor da lista.")
    if target == unit:
        raise BadRequestError("O projeto já é deste setor.")
    if target == _parent(ctx, unit):
        raise BadRequestError(
            f'{target} é a unidade acima: marque o projeto em "Compartilhar com {target}".'
        )
    return unit


def share_direct(ctx: Ctx, workspace_id: str, project_id: str, target: str) -> None:
    unit = _direct_target(ctx, workspace_id, project_id, target)
    ctx.run(
        "INSERT INTO project_shares(project_id, unit, from_unit, shared_by, kind) "
        "VALUES (%s,%s,%s,%s,'direct') ON DUPLICATE KEY UPDATE project_shares.project_id = project_shares.project_id",
        (project_id, target, unit, ctx.user_id),
    )
    log_activity(
        ctx, workspace_id, "project.shared", project_id, data={"unit": target, "direct": True}
    )


def unshare_direct(ctx: Ctx, workspace_id: str, project_id: str, target: str) -> None:
    _direct_target(ctx, workspace_id, project_id, target)
    ctx.run(
        "DELETE FROM project_shares WHERE project_id = %s AND unit = %s AND kind = 'direct'",
        (project_id, target),
    )
    log_activity(
        ctx, workspace_id, "project.unshared", project_id, data={"unit": target, "direct": True}
    )


# ---------- objetivos (OKR) ----------


def _holds_objective(ctx: Ctx, workspace_id: str, unit: str, objective_id: str) -> str | None:
    """Espaço dono do objetivo, se este espaço é o dono ou a unidade dele o recebeu."""
    if not is_uuid(objective_id):
        return None
    row = ctx.one(
        "SELECT o.workspace_id FROM objectives o WHERE o.id = %s AND (o.workspace_id = %s "
        "OR EXISTS (SELECT 1 FROM objective_shares s WHERE s.objective_id = o.id AND s.unit = %s))",
        (objective_id, workspace_id, unit),
    )
    return str(row["workspace_id"]) if row else None


def share_objective_up(ctx: Ctx, workspace_id: str, objective_id: str) -> None:
    unit, parent = _gestor_unit(ctx, workspace_id)
    owner = _holds_objective(ctx, workspace_id, unit, objective_id)
    if not owner:
        raise ForbiddenError()
    ctx.run(
        "INSERT INTO objective_shares(objective_id, unit, from_unit, shared_by) "
        "VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE objective_shares.objective_id = objective_shares.objective_id",
        (objective_id, parent, unit, ctx.user_id),
    )
    log_activity(
        ctx, owner, "objective.shared", data={"objective_id": objective_id, "unit": parent}
    )


def unshare_objective_up(ctx: Ctx, workspace_id: str, objective_id: str) -> None:
    """Desfaz o compartilhamento deste nível e tudo o que foi repassado acima dele."""
    unit, _parent_unit = _gestor_unit(ctx, workspace_id)
    owner = _holds_objective(ctx, workspace_id, unit, objective_id)
    if not owner:
        raise ForbiddenError()
    above = [u["sigla"] for u in _chain(ctx, unit)[1:]]
    ctx.run(
        "DELETE FROM objective_shares WHERE objective_id = %s AND unit IN %s",
        (objective_id, above),
    )
    log_activity(
        ctx, owner, "objective.unshared", data={"objective_id": objective_id, "unit": unit}
    )


def _owner(ctx: Ctx, project_id: str) -> str:
    row = ctx.one("SELECT workspace_id FROM projects WHERE id=%s", (project_id,))
    assert row
    return str(row["workspace_id"])
