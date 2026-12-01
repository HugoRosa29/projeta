# Implantação no Dokploy

Produção usa `docker-compose.prod.yml`. O `docker-compose.yml` continua sendo o de desenvolvimento local e não deve ser usado no servidor.

Diferenças do arquivo de produção:

- Nenhuma porta é publicada no host. O banco e a API só são acessíveis pela rede interna do Compose; o Dokploy encaminha o domínio para o serviço `web` na porta interna 80.
- Não há serviço de banco: a API usa o MySQL da Terracap, administrado pelo time de banco (backup e monitoramento são deles). A `DATABASE_URL` é obrigatória: sem ela, o Compose recusa subir.
- A API não tem `container_name` fixo, para não conflitar com outras instalações no mesmo servidor.

Os serviços `api` e `web`, os healthchecks e a ordem de partida (`api` saudável → `web`) são os mesmos do desenvolvimento. O Nginx do `web` serve a interface e faz proxy de `/api/` e `/health` para `api:8000` (ver `frontend/nginx.conf`). As migrações são aplicadas quando a API inicia.

## Passo a passo

No serviço Compose do projeto (ex.: `projeta-compose`), com a branch `main`:

1. **General → Compose Path:** troque `./docker-compose.yml` por `./docker-compose.prod.yml` e salve.
2. **Environment:** defina as variáveis abaixo. Não grave valores reais no repositório.

   ```dotenv
   DATABASE_URL=mysql://<usuario>:<senha>@<host>:3306/<banco>
   COOKIE_SECURE=true
   ```

   Usuário, senha, host e banco vêm do time de banco. Se a senha tiver símbolos como `@`, `:`, `/`, `#` ou `%`, codifique-os na URL (`@` vira `%40`, por exemplo). O banco precisa ser criado em `utf8mb4` com colação `utf8mb4_0900_as_ci`, e o usuário precisa de `CREATE`, `ALTER`, `DROP`, `INDEX`, `REFERENCES`, `SELECT`, `INSERT`, `UPDATE` e `DELETE` nele, porque a API aplica as migrações na partida. Não é preciso `SUPER`, `TRIGGER` nem permissão de criar rotinas: o PROJETA não usa gatilhos nem funções armazenadas.

   O PROJETA grava e lê todos os instantes em UTC; a API fixa o fuso da própria conexão, então o fuso do servidor não importa.

   `COOKIE_SECURE=true` é obrigatório quando o domínio usa HTTPS: o cookie de sessão passa a ser enviado só por conexão segura. Deixe `false` apenas em acesso por HTTP simples.

3. **Domains:** adicione o domínio com **Service Name** `web` e **Container Port** `80`. Ative HTTPS (Let's Encrypt) se o domínio for público.
4. Faça o deploy pela interface do Dokploy.

## Variáveis opcionais

Mesmos nomes e padrões do desenvolvimento (ver `.env.example`):

| Variável | Padrão | Uso |
| --- | --- | --- |
| `GIA_SERVICE` | `http://gia-api` | Endereço do GIA, precisa ser alcançável a partir do servidor |
| `GIA_ENDPOINT` | `/auth/autenticar` | Rota de autenticação do GIA |
| `GIA_SYSTEM_ID` | `653` | Código do sistema no GIA |
| `GIA_VERIFY_SSL` | `true` | Verificação de certificado do GIA |
| `FILEHUB_URL` | vazio | Endereço do FileHub (`https://filehubkit.terracap.df.gov.br` em produção). Vazio desliga os arquivos dos projetos |
| `FILEHUB_APP_KEY` | vazio | Chave da funcionalidade no FileHub (segredo; define pasta, tipos aceitos e tamanho máximo) |
| `FILEHUB_VERIFY_SSL` | `true` | Verificação de certificado do FileHub |
| `FILEHUB_MAX_MB` | `20` | Teto por arquivo no PROJETA; deixe menor ou igual ao limite da chave no FileHub |
| `ASSISTANT_PROVIDER` | `mock` | `openai` para o assistente real |
| `OPENAI_API_KEY` | vazio | Chave do provedor, quando `ASSISTANT_PROVIDER=openai` |
| `OPENAI_MODEL` | `gpt-5.5` | Modelo do provedor |
| `OPENAI_REASONING_EFFORT` | `low` | Esforço de raciocínio: o maior fator de latência. `none` (gpt-5.1+) ou `minimal` (gpt-5) são mais rápidos; `medium` é o padrão do provedor |
| `OPENAI_TEXT_VERBOSITY` | `low` | Tamanho das respostas (`low`, `medium`, `high`) |

O `docker-compose.override.yml` local (que fixa `gia-api` a um IP) não é versionado nem usado em produção. Se o servidor não resolver `gia-api`, aponte `GIA_SERVICE` para um nome ou IP que ele alcance — observando que o GIA roteia pelo nome do host.

## Validação local do arquivo

```bash
DATABASE_URL=mysql://u:p@h:3306/b docker compose -f docker-compose.prod.yml config -q
```

Use uma URL fictícia só para essa checagem. Sem `DATABASE_URL`, o comando falha com a mensagem pedindo a variável.

## Ainda não validado

Este guia descreve a configuração; o deploy em si e a operação de produção ainda precisam ser validados. Backup e restauração do banco são do time de banco. As migrações foram testadas só contra o MySQL 8.4 em Docker, não contra a instância da Terracap.

## Levar um espaço de uma instalação para outra

Serve, por exemplo, para trazer um espaço do ambiente local para a produção.

1. Na instalação de origem, abra **Configurações** no espaço e clique em **Exportar espaço**. Só o Gestor exporta. O arquivo `.json` leva:
   - projetos, com capa, TAP/TEP, notas semanais e campos livres;
   - tarefas, subtarefas e dependências;
   - comentários e histórico;
   - pessoas, identificadas pela matrícula.

   Tarefas pessoais de outras pessoas não saem.
2. Na instalação de destino, em **Configurações → Espaços → Importar espaço**, escolha o arquivo e o destino. Pode ser um espaço de equipe novo ou um espaço onde você é Gestor.
3. Nada do destino é sobrescrito, porque tudo entra como registro novo. Pessoas que já têm conta no destino são vinculadas pela matrícula. As que não têm viram convite pendente ao projeto e entram no primeiro login pelo GIA.
4. Comentários e notas de quem não tem conta no destino ficam no nome de quem importou. Nos comentários, o nome original aparece no início do texto.

O arquivo contém o conteúdo do espaço. Guarde-o como dado sensível e apague-o depois de importar.
