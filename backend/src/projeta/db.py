"""Acesso ao MySQL: pool, migrações versionadas e unidade de trabalho por requisição.

Convenções que o resto do código assume (o driver as aplica aqui, em um lugar só):
- instantes são `DATETIME(6)` em UTC; o Python recebe e entrega `datetime` com fuso UTC;
- colunas JSON voltam como `dict`/`list`; para gravar, embrulhe o valor em `Jsonb(...)`;
- colunas booleanas (`TINYINT(1)`) voltam como `bool` (lista em `BOOL_COLUMNS`);
- ids são `CHAR(36)` (texto) e o banco os gera com `UUID()`;
- uma lista/tupla como parâmetro vira `(a, b, c)`: escreva `WHERE id IN %s`.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import pymysql
from pymysql.constants import FIELD_TYPE
from pymysql.converters import conversions, convert_datetime
from pymysql.cursors import DictCursor

from .settings import get_settings

logger = logging.getLogger(__name__)

# Erro-base do driver, para quem precisa capturar falha de banco sem importar o driver.
DatabaseError = pymysql.MySQLError

# Do código-fonte (make migrate, testes) as migrações estão em backend/migrations_mysql. Instalado
# como pacote (imagem da API), o módulo vive em site-packages e a imagem informa o caminho.
MIGRATIONS_DIR = Path(
    os.environ.get("MIGRATIONS_DIR") or Path(__file__).resolve().parents[2] / "migrations_mysql"
)

# TINYINT(1) não diz se é booleano para o driver; a lista vem do esquema e tem teste de conferência.
BOOL_COLUMNS = frozenset(
    {"is_milestone", "notify_email", "notify_inapp", "ok", "shared_up", "can_repass"}
)


class Jsonb:
    """Valor para coluna JSON. Sem o embrulho, dict/list não são parâmetros válidos."""

    __slots__ = ("obj",)

    def __init__(self, obj: Any) -> None:
        self.obj = obj


def _utc(value: str | bytes | None) -> datetime | None:
    parsed = convert_datetime(value)
    return parsed.replace(tzinfo=UTC) if isinstance(parsed, datetime) else parsed


_CONVERSIONS = conversions.copy()
_CONVERSIONS[FIELD_TYPE.DATETIME] = _utc
_CONVERSIONS[FIELD_TYPE.TIMESTAMP] = _utc
_CONVERSIONS[FIELD_TYPE.JSON] = lambda v: None if v is None else json.loads(v)


def _adapt(value: Any) -> Any:
    """Converte um parâmetro Python no que o driver sabe escrever."""
    if isinstance(value, Jsonb):
        return json.dumps(value.obj, ensure_ascii=False, default=_json_default)
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        items = tuple(_adapt(v) for v in value)
        return items or (None,)  # `IN ()` não existe; `IN (NULL)` nunca casa
    return value


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    raise TypeError(f"{type(value).__name__} não é serializável em JSON")


def _adapt_params(params: Any) -> Any:
    if params is None:
        return None
    if isinstance(params, dict):
        return {k: _adapt(v) for k, v in params.items()}
    return tuple(_adapt(v) for v in params)


def _fix_row(row: dict[str, Any]) -> dict[str, Any]:
    for name in BOOL_COLUMNS & row.keys():
        if row[name] is not None:
            row[name] = bool(row[name])
    return row


class Result:
    """Resultado de uma consulta, com a mesma forma que o resto do código já usa."""

    def __init__(self, cursor: pymysql.cursors.Cursor | None, rows: list[dict] | None = None):
        self._cursor = cursor
        self._rows = rows

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount if self._cursor is not None else len(self._rows or [])

    def fetchall(self) -> list[dict]:
        rows = self._rows if self._rows is not None else list(self._cursor.fetchall())
        return [_fix_row(r) for r in rows]

    def fetchone(self) -> dict | None:
        if self._rows is not None:
            return _fix_row(self._rows[0]) if self._rows else None
        row = self._cursor.fetchone()
        return _fix_row(row) if row else None


_INSERT_RETURNING = re.compile(
    r"^\s*INSERT\s+INTO\s+(?P<table>\w+)\s*\((?P<cols>[^)]*)\)\s*(?P<rest>VALUES\b.*?)"
    r"\s+RETURNING\s+(?P<ret>.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)


_UPDATE_RETURNING = re.compile(
    r"^\s*UPDATE\s+(?P<table>\w+)\s+SET\s+(?P<set>.+?)\s+WHERE\s+(?P<where>.+?)"
    r"\s+RETURNING\s+(?P<ret>.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)
_PLACEHOLDER = r"(?:%s|%\(\w+\)s)"
_KEY_WHERE = re.compile(rf"^\w+\s*=\s*{_PLACEHOLDER}(?:\s+AND\s+\w+\s*=\s*{_PLACEHOLDER})*$", re.I)


class Connection:
    """Uma transação do MySQL. Confirma ou desfaz quando o bloco `with` do pool termina."""

    def __init__(self, raw: pymysql.connections.Connection) -> None:
        self._raw = raw
        self._savepoints = 0

    def execute(self, sql: str, params: Any = None) -> Result:
        match = _INSERT_RETURNING.match(sql)
        if match:
            return self._insert_returning(match, params)
        match = _UPDATE_RETURNING.match(sql)
        if match:
            return self._update_returning(match, params)
        cur = self._raw.cursor()
        cur.execute(sql, _adapt_params(params))
        return Result(cur)

    def _insert_returning(self, match: re.Match[str], params: Any) -> Result:
        """O MySQL não tem RETURNING: gera o id aqui, insere e relê a linha.

        Só vale para `INSERT INTO t(colunas) VALUES (...)` em tabela com chave `id`. Quando a
        coluna `id` já está na lista, usa o valor dado. A releitura ocorre na mesma transação.
        """
        table, cols = match["table"], [c.strip() for c in match["cols"].split(",")]
        ret = re.sub(r"::\w+", "", match["ret"])
        rest = match["rest"]
        if "id" in cols:
            raise ValueError("INSERT ... RETURNING com `id` explícito: releia a linha à parte.")
        new_id = str(uuid.uuid4())
        if isinstance(params, dict):
            params = {**params, "_new_id": new_id}
            placeholder = "%(_new_id)s"
        else:
            params = (new_id, *params)
            placeholder = "%s"
        rest = re.sub(r"^VALUES\s*\(", f"VALUES ({placeholder}, ", rest, count=1, flags=re.I)
        self.execute(f"INSERT INTO {table}(id, {', '.join(cols)}) {rest}", params)
        row = self.execute(f"SELECT {ret} FROM {table} WHERE id = %s", (new_id,)).fetchone()
        return Result(None, [row] if row else [])

    def _update_returning(self, match: re.Match[str], params: Any) -> Result:
        """`UPDATE ... WHERE chave = ... RETURNING`: atualiza e relê pela mesma chave.

        Só aceita WHERE feito de igualdades com parâmetros sobre colunas que o SET não altera;
        qualquer outra forma levanta erro, porque a releitura poderia não achar a linha.
        """
        table, where = match["table"], match["where"].strip()
        ret = re.sub(r"::\w+", "", match["ret"])
        cols = re.findall(r"(\w+)\s*=", where)
        if not _KEY_WHERE.match(where) or any(re.search(rf"\b{c}\s*=", match["set"]) for c in cols):
            raise ValueError(
                "UPDATE ... RETURNING só é aceito com WHERE `coluna = %s [AND ...]` em colunas "
                "que o SET não muda. Faça o UPDATE e a leitura em comandos separados."
            )
        self.execute(f"UPDATE {table} SET {match['set']} WHERE {where}", params)
        n = len(re.findall(_PLACEHOLDER, where))
        tail = params if isinstance(params, dict) else tuple(params)[-n:]
        if isinstance(params, dict):
            names = re.findall(r"%\((\w+)\)s", where)
            tail = {k: params[k] for k in names}
        row = self.execute(f"SELECT {ret} FROM {table} WHERE {where}", tail).fetchone()
        return Result(None, [row] if row else [])

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Ponto de salvamento: desfaz só o bloco se ele levantar exceção."""
        self._savepoints += 1
        name = f"sp_{self._savepoints}"
        self._raw.cursor().execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self._raw.cursor().execute(f"ROLLBACK TO SAVEPOINT {name}")
            raise
        else:
            self._raw.cursor().execute(f"RELEASE SAVEPOINT {name}")


class _Pool:
    """Pool mínimo: as conexões são reaproveitadas e revalidadas (`ping`) ao sair do repouso."""

    def __init__(self, url: str, size: int = 10) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("mysql", "mysql+pymysql"):
            raise ValueError(
                "DATABASE_URL deve ser mysql://usuario:senha@host:3306/banco "
                f"(recebido esquema {parts.scheme!r})."
            )
        self._kwargs = {
            "host": parts.hostname or "127.0.0.1",
            "port": parts.port or 3306,
            "user": unquote(parts.username or ""),
            "password": unquote(parts.password or ""),
            "database": (parts.path or "/").lstrip("/"),
            "charset": "utf8mb4",
            "cursorclass": DictCursor,
            "conv": _CONVERSIONS,
            "autocommit": False,
            # Fuso UTC e isolamento READ COMMITTED (o padrão do PostgreSQL, de onde o SQL veio).
            "init_command": "SET time_zone = '+00:00', transaction_isolation = 'READ-COMMITTED', "
            "sql_mode = CONCAT(@@sql_mode, ',PIPES_AS_CONCAT'), "  # `||` concatena, como no SQL padrão
            "group_concat_max_len = 1048576",  # listas agregadas com ORDER BY não podem truncar
        }
        self._idle: queue.LifoQueue[pymysql.connections.Connection] = queue.LifoQueue()
        self._slots = threading.BoundedSemaphore(size)

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        self._slots.acquire()
        raw = None
        try:
            try:
                raw = self._idle.get_nowait()
                raw.ping(reconnect=True)
            except queue.Empty:
                raw = pymysql.connect(**self._kwargs)
            conn = Connection(raw)
            try:
                yield conn
            except BaseException:
                raw.rollback()
                raise
            else:
                raw.commit()
        except BaseException:
            if raw is not None:
                with suppress(pymysql.MySQLError):
                    raw.close()
                raw = None
            raise
        finally:
            if raw is not None:
                self._idle.put(raw)
            self._slots.release()

    def close(self) -> None:
        while True:
            try:
                self._idle.get_nowait().close()
            except queue.Empty:
                return
            except pymysql.MySQLError:
                continue


_pool: _Pool | None = None


def get_pool() -> _Pool:
    global _pool
    if _pool is None:
        _pool = _Pool(get_settings().database_url)
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@dataclass
class Ctx:
    """Contexto explícito: conexão (transação) + usuário vindo da sessão autenticada.

    Interface, assistente e rotinas agendadas chamam os mesmos serviços com um Ctx.
    """

    conn: Connection
    user_id: str

    def all(self, sql: str, params: Any = None) -> list[dict]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: Any = None) -> dict | None:
        return self.conn.execute(sql, params).fetchone()

    def run(self, sql: str, params: Any = None) -> None:
        self.conn.execute(sql, params)


@contextmanager
def transaction() -> Iterator[Connection]:
    """Uma transação: confirma ao sair, desfaz se houver exceção."""
    with get_pool().connection() as conn:
        yield conn


@contextmanager
def uow(user_id: str) -> Iterator[Ctx]:
    with transaction() as conn:
        yield Ctx(conn, user_id)


def migration_files() -> list[Path]:
    """Arquivos de migração em ordem. Nenhum encontrado é erro de empacotamento, não banco novo."""
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        raise RuntimeError(
            f"Nenhuma migração SQL encontrada em {MIGRATIONS_DIR}. "
            "Confira se backend/migrations_mysql foi copiado para a imagem "
            "ou defina MIGRATIONS_DIR com o diretório dos arquivos .sql."
        )
    return files


def split_statements(script: str) -> list[str]:
    """Separa o script em comandos: cada um termina em `;` no fim de uma linha."""
    lines = [ln for ln in script.splitlines() if not ln.lstrip().startswith("--")]
    return [s.strip() for s in re.split(r";[ \t]*(?:\n|$)", "\n".join(lines)) if s.strip()]


def run_migrations(conn: Connection) -> list[str]:
    """Aplica as migrações pendentes.

    No MySQL todo DDL confirma a transação sozinho: uma migração que falha no meio fica
    aplicada pela metade e **não** é registrada. Corrija o banco à mão e rode de novo.
    O `GET_LOCK` garante que só um processo migra por vez.
    """
    files = migration_files()
    got = conn.execute("SELECT GET_LOCK('projeta_migrate', 60) AS got").fetchone()
    if not got or not got["got"]:
        raise RuntimeError(
            "Outro processo está aplicando migrações há mais de 60 s. Tente de novo."
        )
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name VARCHAR(255) NOT NULL PRIMARY KEY, "
            "applied_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6))"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci"
        )
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations").fetchall()}
        applied: list[str] = []
        for f in files:
            if f.name in done:
                continue
            for statement in split_statements(f.read_text(encoding="utf-8")):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations(name) VALUES (%s)", (f.name,))
            conn.execute("COMMIT")
            applied.append(f.name)
            logger.info("Migração aplicada: %s", f.name)
        return applied
    finally:
        conn.execute("DO RELEASE_LOCK('projeta_migrate')")


def migrate() -> list[str]:
    with transaction() as conn:
        return run_migrations(conn)
