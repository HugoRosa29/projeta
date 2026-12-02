# Implantação na esteira DevOps da Terracap

O PROJETA entra na esteira padrão da Terracap: GitLab → build Docker → Helm no Kubernetes (Rancher). A documentação oficial da esteira está no repositório `documentacao/devops` do GitLab da Terracap; este guia diz só o que é específico do PROJETA. O `docker-compose.yml` continua sendo o de **desenvolvimento local**.

## O que o repositório traz para a esteira

| Arquivo | Para quê |
| --- | --- |
| `.gitlab-ci.yml` | Pipeline do modelo da esteira (build, Sonar, deploy em devdif, homol, devatual e prod) |
| `scripts/setup.sh` | Detecta o ambiente pela tag ou branch. É cópia do modelo e **não deve ser editado** |
| `helm/values-{devdif,homol,devatual,prod}.yaml` | Valores do Helm por ambiente |
| `Dockerfile`, `.ci/nginx.conf`, `.ci/supervisord.conf` | Imagem única do PROJETA |
| `.dockerignore` | Mantém o `.env` local fora da imagem |

**Imagem única.** A esteira publica uma imagem por projeto, então interface e API ficam juntas: o nginx escuta na porta 80, serve a interface e repassa `/api` e `/health` ao uvicorn em `127.0.0.1:8000`, dentro do mesmo contêiner. O `supervisord` mantém os dois processos. As migrações do banco rodam na partida da API.

**Sem volume.** O PROJETA não grava em disco: os arquivos dos projetos ficam no FileHub e os dados no MySQL. Por isso `persistence.enabled` é `false` nos quatro `values`.

## Fluxo de publicação

Segue o fluxo da esteira (ver `documentacao/devops`, `docs/funcionamento-esteira.md`):

| Ação | Resultado |
| --- | --- |
| Merge na `develop` | Build e deploy automático em **devdif** |
| Tag `h*` na `homol` | Build e deploy em **homol**; o pipeline cria a `devatual*` e faz o deploy em **devatual** |
| Tag `v*` na `main` | Build e `DEPLOY - PROD`, que espera o play manual no GitLab |

O trabalho começa em branch a partir da `develop` (`feat/`, `fix/`), com MR para a `develop`; a promoção é `develop` → `homol` → `main` por MR. Regras de numeração e de mensagem das tags estão em `documentacao/devops`, `docs/gitlab.md`.

## Antes da primeira publicação

Os quatro passos do onboarding (`documentacao/devops`, `docs/migracao-projetos.md`) são feitos fora deste repositório:

1. **Domínios e proxy.** Os `values` usam `projeta-devdif`, `projeta-homol`, `projeta-devatual` e `projeta` em `terracap.df.gov.br`. Se o DNS for outro, ajuste `ingress.hosts` nos quatro arquivos.
2. **Banco.** Peça ao DBA o banco MySQL e o usuário de cada ambiente (modelo abaixo).
3. **Repositório e cluster.** Crie o projeto no GitLab, as branches protegidas `main`, `homol` e `develop`, habilite os runners e inclua o projeto no `k8s-connection`.
4. **Namespaces no Rancher** (`projeta-devdif`, `projeta-homol`, `projeta-devatual` e `projeta`).
5. **Variáveis do projeto** no GitLab (próxima seção).

> **Caminho do projeto no GitLab.** Os arquivos assumem `container-infrastructure/projeta` (filho direto do grupo). Se o projeto ficar num subgrupo, troque o caminho em `image.repository` nos quatro `values` e na URL do job `CREATE-TAG-DEVATUAL` do `.gitlab-ci.yml`. A imagem no registry segue o caminho do projeto.

### Variáveis `*_ENV_FILE`

Em `Settings → CI/CD → Variables`, crie uma variável do tipo **file** por ambiente, com **Expand variable reference desmarcado** (senão cada `$` da senha é tratado como referência): `DEVDIF_ENV_FILE`, `HOMOL_ENV_FILE`, `DEVATUAL_ENV_FILE` e `PROD_ENV_FILE`. O pipeline as grava como `.env.develop`, `.env.homol`, `.env.devatual` e `.env.prod`, e o build copia a do ambiente para `/app/.env` dentro da imagem. Mudou um valor: é preciso um build novo.

Conteúdo de cada arquivo (os valores reais ficam só no GitLab; o `backend/.env.example` mostra o formato):

| Variável | Padrão | Observação |
| --- | --- | --- |
| `DATABASE_URL` | — (obrigatória) | `mysql://usuario:senha@host:3306/banco`; símbolos na senha vão codificados (`@` vira `%40`) |
| `COOKIE_SECURE` | `false` | `true` quando o domínio usa HTTPS (o cookie só vai por conexão segura) |
| `SESSION_TTL_DAYS` | `30` | Validade da sessão |
| `GIA_SERVICE` | `http://gia-api` | Precisa ser alcançável de dentro do cluster; o GIA roteia pelo nome do host |
| `GIA_ENDPOINT` | `/auth/autenticar` | Rota de autenticação do GIA |
| `GIA_SYSTEM_ID` | `653` | Código do sistema no GIA |
| `GIA_VERIFY_SSL` | `true` | Verificação de certificado do GIA |
| `FILEHUB_URL` | vazio | Vazio desliga os arquivos dos projetos |
| `FILEHUB_APP_KEY` | vazio | Chave da funcionalidade no FileHub (segredo) |
| `FILEHUB_VERIFY_SSL` | `true` | Verificação de certificado do FileHub |
| `FILEHUB_MAX_MB` | `20` | Teto por arquivo; o ingress e o nginx aceitam até 30 MB por requisição |
| `ASSISTANT_PROVIDER` | `mock` | `openai` para o assistente real |
| `OPENAI_API_KEY` | vazio | Segredo, quando `ASSISTANT_PROVIDER=openai` |
| `OPENAI_MODEL` | `gpt-5.5` | Modelo do provedor |
| `OPENAI_REASONING_EFFORT` | `low` | Esforço de raciocínio, o maior fator de latência |
| `OPENAI_TEXT_VERBOSITY` | `low` | Tamanho das respostas (`low`, `medium`, `high`) |

Se uma das quatro variáveis não existir, o job de build falha ao gravar o arquivo. Para um ambiente que o projeto não usa, remova-o do `.gitlab-ci.yml` e dos `helm/` como diz o guia `configuracoes-cicd.md` da esteira.

### Pedido de banco ao DBA

O banco é um MySQL 8.4. O modelo de e-mail e os IPs de origem do cluster estão em `documentacao/devops`, `docs/permissoes-banco.md`; troque o nome do banco e o usuário e inclua o que é específico do PROJETA:

```
Banco: MySQL 8.4, banco "projeta" (um por ambiente)
Criação: CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_ci
Usuário: com SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX e REFERENCES nesse banco
         (a API aplica as migrações na partida). Não precisa de SUPER, TRIGGER nem de criar rotinas.
Fuso do servidor: qualquer; a API fixa UTC na própria conexão.
```

## Validação local da imagem

O build local precisa de um `.env.<ambiente>` na raiz (ignorado pelo git):

```bash
docker build --build-arg AMBIENTE=develop -t projeta .
docker run --rm -p 8080:80 projeta     # http://localhost:8080 e /health
```

Foi validado assim: a imagem sobe, aplica as migrações no MySQL, serve a interface, responde `/health` e repassa `/api`.

## Ainda não validado

- **O pipeline completo.** Nada disto rodou ainda no GitLab da Terracap, nem no cluster.
- **O build nos runners.** O `Dockerfile` baixa as imagens `node` e `python` e instala pacotes pelo `npm`, `pip` e `apt`. Se os runners de build não alcançarem a internet, é preciso espelhar essas imagens e pacotes no registry da Terracap, como as imagens base da esteira.
- **Segredos na imagem.** Pela convenção da esteira o `.env` vai para dentro da imagem, que fica no registry privado da Terracap. Quem puxar a imagem lê os segredos do ambiente.
- **Health check no Kubernetes.** O `values` não define `readinessProbe`; com `strategy: Recreate` a aplicação responde 502 por alguns segundos depois de cada deploy. A API expõe `/health`, mas não verifiquei o formato que o `generic-chart-all` espera para a probe.
- **Se a API cair** dentro do contêiner, o `supervisord` a reinicia; o nginx responde 502 enquanto isso e o Kubernetes não percebe.
- **`securityContext` dos `values`** (`privileged: true`, `runAsUser: 0`) é o do modelo da esteira, copiado sem mudança.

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
