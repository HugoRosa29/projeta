-- Pastas para projetos recebidos pelo organograma: a COTIN guarda o projeto que subiu da DIGTI
-- numa pasta da própria COTIN, e o panorama dela passa a mostrá-lo no bloco da pasta em vez do
-- bloco da área de origem. A colocação é de quem recebeu: o dono não a vê e continua com a
-- própria pasta em projects.folder_id. Um projeto fica em no máximo uma pasta por espaço.
-- Excluir a pasta (ou o projeto) apaga a colocação; o projeto volta ao bloco da área.

-- Alvo da chave composta abaixo: garante que a pasta é do mesmo espaço da colocação.
ALTER TABLE project_folders ADD CONSTRAINT project_folders_id_ws UNIQUE (id, workspace_id);

CREATE TABLE project_folder_placements (
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  folder_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, project_id),
  FOREIGN KEY (folder_id, workspace_id) REFERENCES project_folders(id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX project_folder_placements_folder ON project_folder_placements(folder_id);
