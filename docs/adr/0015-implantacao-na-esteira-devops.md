# ADR 0015 — Implantação na esteira DevOps da Terracap

- **Estado:** proposto (rascunho de agente; falta uma pessoa aceitar ou recusar)
- **Contexto de origem:** o PROJETA vai para o GitLab da Terracap e entra na esteira padrão (GitLab → Docker → Helm no Kubernetes/Rancher), no lugar do Compose com Dokploy.

## Contexto

A esteira publica **uma imagem por projeto** e faz o deploy de **um Deployment** por ambiente (`generic-chart-all`). O PROJETA tinha dois contêineres (API e nginx com a interface) e um Compose de produção para o Dokploy. O banco passou a ser o MySQL da Terracap (ADR 0014), fora do projeto.

## Decisão proposta

1. **Imagem única** (`Dockerfile` na raiz): estágio Node compila a interface; a imagem final é Python com nginx e `supervisord`. O nginx escuta na porta 80, serve a interface e repassa `/api` e `/health` ao uvicorn em `127.0.0.1:8000`. O mesmo domínio atende interface e API, então o cookie de sessão continua sem CORS.
2. **Arquivos do modelo da esteira** copiados e preenchidos: `.gitlab-ci.yml`, `scripts/setup.sh` (sem alteração) e `helm/values-*.yaml`. Os quatro ambientes do modelo (devdif, homol, devatual, prod) ficam; quem não precisar de um remove-o como o guia da esteira manda.
3. **Sem volume** (`persistence.enabled: false`): o PROJETA não grava em disco.
4. **Configuração por ambiente** nas variáveis `*_ENV_FILE` do GitLab, gravadas na imagem no build, como em todos os projetos da esteira.
5. **O `docker-compose.prod.yml` e o guia do Dokploy saíram.** O `docker-compose.yml` fica só para desenvolvimento.

## Consequências

- Dois processos num contêiner: se a API cair, o `supervisord` a reinicia e o nginx responde 502 nesse intervalo; o Kubernetes não percebe, porque os `values` não têm `readinessProbe`.
- Os segredos de cada ambiente ficam dentro da imagem, no registry privado.
- O limite de envio é 30 MB por requisição (nginx e ingress), acima do teto de 20 MB por arquivo do `FILEHUB_MAX_MB`.
- O caminho do projeto no GitLab (`container-infrastructure/projeta`) é uma suposição: ele define o caminho da imagem no registry.
- Não validado: o pipeline no GitLab da Terracap, o cluster e o acesso dos runners à internet para baixar imagens e pacotes. A imagem foi construída e executada localmente contra o MySQL de desenvolvimento.
