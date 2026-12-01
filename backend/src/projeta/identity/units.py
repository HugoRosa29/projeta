"""Unidades do organograma: da lotação do GIA à sigla, e comparação de nomes de pessoas.

No PostgreSQL isso eram funções do banco; aqui ficam no código para não exigir permissão de
criar rotinas no MySQL da Terracap. A colação das colunas (`utf8mb4_0900_as_ci`) ignora caixa;
para ignorar também o acento, as comparações abaixo pedem `utf8mb4_0900_ai_ci` na hora.
"""

from __future__ import annotations

import re

from ..db import Ctx


def unit_for_allotment(ctx: Ctx, allotment: str) -> str | None:
    """Sigla da unidade para uma lotação, ou None.

    Tenta, nesta ordem: o texto inteiro, o último trecho depois de `/`, `\\` ou `>`, e a
    primeira palavra. Assim `DIRAU`, `COINT/COTIN/DIRAU` e `DIRAU - DIVISÃO DE ...` levam à
    mesma unidade.
    """
    text = (allotment or "").strip()
    candidates = [text, re.sub(r"^.*[/\\>]", "", text).strip(), text.split(" ")[0] if text else ""]
    for candidate in candidates:
        if not candidate:
            continue
        row = ctx.one(
            "SELECT sigla FROM org_units WHERE sigla COLLATE utf8mb4_0900_ai_ci = %s", (candidate,)
        )
        if row:
            return row["sigla"]
    return None


def name_key(expr: str) -> str:
    """Trecho de SQL que normaliza um nome para comparar: só letras, sem caixa e sem acento.

    `expr` é uma coluna ou um marcador `%s`; nunca texto vindo da pessoa usuária.
    """
    return f"TRIM(REGEXP_REPLACE({expr}, '[^[:alpha:]]+', ' ')) COLLATE utf8mb4_0900_ai_ci"
