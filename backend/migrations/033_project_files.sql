-- Arquivos do projeto. O conteúdo fica no FileHub (antivírus + MinIO); aqui fica só o vínculo
-- com o projeto e o que a tela mostra. O nome original é guardado aqui porque o FileHub salva o
-- objeto como <uuid>.<ext> e descarta o nome.
--
-- `filehub_id` nunca sai para o navegador: o GET do FileHub entrega qualquer arquivo a quem tem
-- a APP-KEY, sem checar dono nem expiração. Quem decide o acesso é esta tabela + o acesso ao
-- projeto; o download passa sempre pelo PROJETA.
CREATE TABLE project_files (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id   uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  filehub_id   text NOT NULL UNIQUE,
  name         text NOT NULL,
  content_type text NOT NULL,
  size_bytes   bigint NOT NULL CHECK (size_bytes > 0),
  uploaded_by  uuid REFERENCES users(id) ON DELETE SET NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX project_files_project ON project_files(project_id, created_at DESC);
