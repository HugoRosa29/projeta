# ADR 0014 — Banco de dados: MySQL 8.4 da Terracap

- **Estado:** proposto (rascunho de agente; falta uma pessoa aceitar ou recusar)
- **Contexto de origem:** o time de banco da Terracap administra backup e monitoramento nos bancos que ele mesmo opera e pediu que o PROJETA usasse o banco deles, e não um PostgreSQL próprio no Compose. O banco escolhido é o MySQL 8.4 (LTS).

## Contexto

O PROJETA nasceu em PostgreSQL 17, com SQL escrito à mão (sem ORM). Nenhuma extensão era usada (nem pgvector), mas o SQL usava recursos próprios do PostgreSQL: colunas `uuid`, arrays de texto, `jsonb`, `ON CONFLICT`, `RETURNING`, `DISTINCT ON`, `ILIKE`, índices parciais, funções em SQL e uma trava consultiva na migração.

## Decisão proposta

1. **O banco é um MySQL 8.4 administrado pelo time de banco.** O Compose de produção não tem serviço de banco; a API recebe `DATABASE_URL=mysql://...`. O Compose de desenvolvimento sobe `mysql:8.4` na porta 53306.
2. **Esquema novo, a partir do final do antigo.** `backend/migrations_mysql/001_baseline.sql` reproduz o esquema que as migrações 001–033 do PostgreSQL produziam; `002_org_units_seed.sql` traz o organograma. As migrações antigas ficam em `backend/migrations/` como histórico e **não são mais aplicadas**. Daqui em diante, mudança de esquema é um arquivo novo em `backend/migrations_mysql/`.
3. **Só `db.py` fala com o driver** (PyMySQL). Ele concentra as convenções abaixo, para os serviços não repetirem.
4. **Convenções do esquema:**
   - ids são `CHAR(36)` com `DEFAULT (UUID())`; para o código continuam sendo texto;
   - instantes são `DATETIME(6)` **em UTC**; a conexão fixa `time_zone = '+00:00'` e o Python recebe `datetime` com fuso UTC. Não se usa `TIMESTAMP`, que acaba em 2038;
   - booleanos são `TINYINT(1)`; `db.BOOL_COLUMNS` diz quais colunas voltam como `bool` (há teste que a confere com o esquema);
   - listas e objetos são `JSON`; para gravar, o valor vai em `Jsonb(...)`. As antigas colunas de array (`labels`, `roles`, `affects`) são arrays JSON;
   - colação `utf8mb4_0900_as_ci`: ignora caixa e **não** ignora acento, como a rotina `lower()` já fazia no PostgreSQL. Por isso os índices `lower(coluna)` viraram índices simples;
   - índice parcial virou índice funcional com `CASE` (por exemplo, uma sprint ativa por projeto), e o `NULL` não repete.
5. **Sem gatilhos, funções armazenadas nem rotinas.** `projeta_unit_for_allotment` e `projeta_name_key` viraram código em `identity/units.py`. Assim o usuário do banco não precisa de `SUPER`, `TRIGGER` nem de criar rotinas, que o time de banco costuma negar.
6. **Sem `RETURNING`:** `INSERT ... RETURNING` gera o id no Python, insere e relê a linha; `UPDATE ... RETURNING` atualiza e relê pela mesma chave, e só aceita um `WHERE` de igualdades sobre colunas que o `SET` não muda (senão levanta erro, em vez de reler a linha errada).
7. **Sessão:** `READ COMMITTED` (o padrão do PostgreSQL, de onde o SQL veio), `PIPES_AS_CONCAT` (para `||` concatenar) e `group_concat_max_len` de 1 MB.

## Consequências

- **Três regras de `CHECK` saíram do banco**, porque o MySQL recusa `CHECK` em coluna com ação de chave estrangeira (`ON DELETE`): uma tarefa não ser pai de si mesma (`tasks_parent_not_self`), a tarefa ter projeto ou dono (`tasks_check`) e uma tarefa não depender de si mesma (`task_dependencies_check`). Os serviços já validavam as três; o banco deixou de ser a segunda barreira. A restrição das funções de projeto (`project_members.roles`) segue como `CHECK` com `JSON_CONTAINS`.
- **Migração não é transacional.** Todo DDL do MySQL confirma a transação sozinho. Se uma migração falhar no meio, ela fica aplicada pela metade e não é registrada; é preciso corrigir o banco à mão. Por isso toda migração nova deve ser pequena. Um `GET_LOCK` impede dois processos de migrarem juntos.
- **Ordem de listas agregadas.** `JSON_ARRAYAGG` não ordena. Onde a ordem importa, usa-se `GROUP_CONCAT(... ORDER BY ...)` (tarefas) ou ordenação no Python (organograma).
- **Ordenação de `NULL`.** O MySQL põe `NULL` primeiro; o PostgreSQL, por último. As consultas que dependiam disso ganharam `col IS NULL, col`.
- **Soma devolve `DECIMAL`.** Totais que a interface lê como número usam `CAST(... AS SIGNED)` ou `AS DOUBLE`.
- **Dados existentes** não são migrados por script. Quem tem dados no PostgreSQL pode levar cada espaço pela exportação e importação de espaço (ver o guia de implantação). Não verifiquei, para esta troca, o que a exportação deixa de fora; confira com um espaço real antes de desligar o PostgreSQL.
- **Testes de migração de dados antigos saíram** (`test_migracao_*`): eles testavam as migrações 016, 019, 022, 023 e 024 do PostgreSQL, que não existem no esquema novo.
- **Validado só contra o MySQL 8.4 em Docker.** Falta validar contra a instância da Terracap (privilégios do usuário, `sql_mode` do servidor e colação padrão).
