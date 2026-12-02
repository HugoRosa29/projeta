# ADR 0013 — Arquivos do projeto no FileHub

- **Estado:** proposto (rascunho de agente; falta uma pessoa aceitar ou recusar)
- **Contexto de origem:** pedido de ter arquivos em cada projeto, guardados no FileHub (FileHubKit) da Terracap.

## Contexto

O projeto não tinha onde guardar documentos (atas, termos, planilhas). A Terracap já tem o FileHub, que recebe o arquivo em base64, passa no antivírus (ClamAV) e grava no MinIO na pasta da chave de funcionalidade (APP-KEY). A chave também define os tipos aceitos (domínio 557) e o tamanho máximo.

Dois pontos do contrato do FileHub pesam na decisão:

- `GET /api/file/{id}` entrega o arquivo a quem tiver qualquer APP-KEY válida. Não confere se o arquivo é da pasta da chave nem se expirou.
- `POST /api/upload/delete` só marca como expirado. O objeto continua no MinIO e continua baixável pelo GET.

## Decisão proposta

1. **O FileHub guarda o conteúdo; o PROJETA guarda o vínculo** (`project_files`, migração 033): projeto, ID no FileHub, nome original, tipo, tamanho, quem enviou e quando. O nome original fica aqui porque o FileHub salva `<uuid>.<ext>`.
2. **O ID do FileHub nunca chega ao navegador.** Download e exclusão passam pelo PROJETA, que confere o acesso ao projeto e então busca o arquivo no FileHub. Com isso a regra de acesso é a do projeto, e não a da APP-KEY.
3. **Só `work/filehub.py` fala com o FileHub.** A APP-KEY vem de `FILEHUB_APP_KEY` e não vai para log. Sem `FILEHUB_URL` ou sem chave, a aba aparece como "não configurada".
4. **Permissões no servidor:** listar e baixar segue a leitura do projeto, inclusive para quem o recebeu pelo organograma. Enviar exige `task.write` com vínculo e projeto ativo (`can_write`). Excluir pode quem gerencia o projeto, ou quem enviou e ainda pode escrever nele. Arquivo de outro projeto ou inexistente responde 403.
5. **Tipo pela extensão, conferido pelo conteúdo:** PDF, imagens (PNG/JPEG/WebP), Office (docx/xlsx/pptx e doc/xls/ppt), ODF e txt/csv. HTML e SVG ficam de fora. O download vai sempre como anexo, com `nosniff` e com o tipo registrado no PROJETA (não o que o FileHub devolve).
6. **Teto próprio por arquivo** (`FILEHUB_MAX_MB`, padrão 20) e até 300 arquivos por projeto, conferidos antes de enviar ao FileHub.
7. **Excluir apaga a linha primeiro** e depois tenta expirar no FileHub. Se o FileHub estiver fora do ar, a exclusão vale do mesmo jeito: o acesso já acabou no PROJETA.
8. **Histórico sem conteúdo:** a atividade registra só o nome do arquivo enviado ou excluído.

## Consequências

- Os objetos não são apagados do MinIO: o FileHub não tem rota para isso. Excluir projeto (cascata) também não expira os arquivos no FileHub.
- Todo o tráfego sai do servidor do PROJETA, que conta como um único IP no limite de 60 req/min do FileHub. Muitos downloads ao mesmo tempo podem receber "pedidos demais". Se isso acontecer, as saídas são liberar o IP no FileHub ou guardar um cache curto no PROJETA.
- O arquivo passa inteiro pela memória da API, no envio e no download, e vai como base64 no envio (+33%). Por isso o teto por arquivo deve ficar baixo.
- **A validar em homologação:** a coleção diz que o FileHub tira a extensão do MIME (`image/png` → `png`). Para Office, o MIME real (`application/vnd.openxmlformats-officedocument...`) pode não virar `docx` e ser recusado com 401. Os MIMEs enviados estão em `files.TYPES`.
- A exportação/importação do espaço não leva os arquivos.
- O assistente não lista nem envia arquivos: isso mexe em `assistant/tools.py`, que é decisão humana.
