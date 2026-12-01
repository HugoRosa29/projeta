-- Baseline MySQL 8.4: esquema final equivalente às migrações PostgreSQL 001-033.
-- Instantes: DATETIME(6) sempre em UTC (a conexão fixa time_zone='+00:00').
-- Booleanos: TINYINT(1). Listas e objetos: JSON. Colação: utf8mb4_0900_as_ci (sem caixa, com acento).

CREATE TABLE org_units (
  sigla VARCHAR(255) NOT NULL,
  label VARCHAR(500) NOT NULL DEFAULT '',
  parent VARCHAR(255),
  CONSTRAINT org_units_parent_fkey FOREIGN KEY (parent) REFERENCES org_units(sigla),
  PRIMARY KEY (sigla)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE users (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  email VARCHAR(255) NOT NULL,
  name VARCHAR(255) NOT NULL,
  timezone VARCHAR(500) NOT NULL DEFAULT 'America/Sao_Paulo',
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  matricula VARCHAR(255),
  gia_code VARCHAR(500),
  allotment VARCHAR(255),
  password_hash VARCHAR(500),
  CONSTRAINT users_email_key UNIQUE (email),
  CONSTRAINT users_identity_ck CHECK (((matricula IS NOT NULL) OR (password_hash IS NOT NULL))),
  CONSTRAINT users_matricula_key UNIQUE (matricula),
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE org_unit_heads (
  sigla VARCHAR(255) NOT NULL,
  name VARCHAR(255) NOT NULL,
  PRIMARY KEY (sigla),
  CONSTRAINT org_unit_heads_sigla_fkey FOREIGN KEY (sigla) REFERENCES org_units(sigla)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE sessions (
  token_hash VARCHAR(255) NOT NULL,
  user_id CHAR(36) NOT NULL,
  expires_at DATETIME(6) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  PRIMARY KEY (token_hash),
  CONSTRAINT sessions_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE user_photos (
  user_id CHAR(36) NOT NULL,
  content_type VARCHAR(500) NOT NULL,
  data LONGBLOB NOT NULL,
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT user_photos_content_type_check CHECK (content_type IN ('image/png', 'image/jpeg', 'image/webp')),
  PRIMARY KEY (user_id),
  CONSTRAINT user_photos_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE workspaces (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  name VARCHAR(255) NOT NULL,
  kind VARCHAR(255) NOT NULL,
  timezone VARCHAR(500) NOT NULL DEFAULT 'America/Sao_Paulo',
  created_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  allotment VARCHAR(255),
  permissions JSON NOT NULL DEFAULT (CAST('{"member": ["task.write", "comment.write"], "viewer": [], "manager": ["project.create", "project.manage", "task.write", "comment.write", "org.view_shared", "okr.manage"]}' AS JSON)),
  org_unit VARCHAR(255),
  CONSTRAINT workspaces_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT workspaces_kind_check CHECK (kind IN ('personal', 'team')),
  CONSTRAINT workspaces_org_unit_fkey FOREIGN KEY (org_unit) REFERENCES org_units(sigla),
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE assistant_usage (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  user_id CHAR(36) NOT NULL,
  latency_ms INT NOT NULL,
  input_tokens INT NOT NULL DEFAULT 0,
  output_tokens INT NOT NULL DEFAULT 0,
  tool_rounds INT NOT NULL DEFAULT 0,
  ok TINYINT(1) NOT NULL,
  error_code VARCHAR(500),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  PRIMARY KEY (id),
  CONSTRAINT assistant_usage_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT assistant_usage_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE invitations (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  email VARCHAR(255) NOT NULL,
  role VARCHAR(500) NOT NULL,
  token_hash VARCHAR(255) NOT NULL,
  invited_by CHAR(36) NOT NULL,
  expires_at DATETIME(6) NOT NULL,
  accepted_at DATETIME(6),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT invitations_invited_by_fkey FOREIGN KEY (invited_by) REFERENCES users(id),
  PRIMARY KEY (id),
  CONSTRAINT invitations_role_check CHECK (role IN ('admin', 'manager', 'member', 'viewer')),
  CONSTRAINT invitations_token_hash_key UNIQUE (token_hash),
  CONSTRAINT invitations_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE objectives (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  period VARCHAR(255) NOT NULL,
  title VARCHAR(500) NOT NULL,
  description TEXT NOT NULL DEFAULT (''),
  owner_id CHAR(36),
  position INT NOT NULL DEFAULT 0,
  created_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT objectives_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT objectives_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT objectives_period_check CHECK ((period REGEXP '^[0-9]{4}-T[1-4]$')),
  PRIMARY KEY (id),
  CONSTRAINT objectives_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_folders (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  name VARCHAR(255) NOT NULL,
  position INT NOT NULL DEFAULT 0,
  created_by CHAR(36),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_folders_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT project_folders_id_ws UNIQUE (id, workspace_id),
  PRIMARY KEY (id),
  CONSTRAINT project_folders_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE workspace_members (
  workspace_id CHAR(36) NOT NULL,
  user_id CHAR(36) NOT NULL,
  role VARCHAR(500) NOT NULL,
  notify_email TINYINT(1) NOT NULL DEFAULT 0,
  notify_inapp TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  PRIMARY KEY (workspace_id, user_id),
  CONSTRAINT workspace_members_role_check CHECK (role IN ('admin', 'manager', 'member', 'viewer')),
  CONSTRAINT workspace_members_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT workspace_members_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE objective_shares (
  objective_id CHAR(36) NOT NULL,
  unit VARCHAR(255) NOT NULL,
  from_unit VARCHAR(255) NOT NULL,
  shared_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT objective_shares_check CHECK ((unit <> from_unit)),
  CONSTRAINT objective_shares_from_unit_fkey FOREIGN KEY (from_unit) REFERENCES org_units(sigla),
  CONSTRAINT objective_shares_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES objectives(id) ON DELETE CASCADE,
  PRIMARY KEY (objective_id, unit),
  CONSTRAINT objective_shares_shared_by_fkey FOREIGN KEY (shared_by) REFERENCES users(id),
  CONSTRAINT objective_shares_unit_fkey FOREIGN KEY (unit) REFERENCES org_units(sigla)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE projects (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  name VARCHAR(255) NOT NULL,
  description TEXT NOT NULL DEFAULT (''),
  status VARCHAR(500) NOT NULL DEFAULT 'active',
  created_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  phase VARCHAR(500),
  approach VARCHAR(500),
  sei_process VARCHAR(500),
  summary VARCHAR(500) NOT NULL DEFAULT '',
  responsible VARCHAR(500) NOT NULL DEFAULT '',
  requester VARCHAR(500) NOT NULL DEFAULT '',
  external_ref VARCHAR(500) NOT NULL DEFAULT '',
  attributes JSON NOT NULL DEFAULT (CAST('[]' AS JSON)),
  progress INT,
  folder_id CHAR(36),
  last_risk_number INT NOT NULL DEFAULT 0,
  CONSTRAINT projects_approach_check CHECK (approach IN ('agile', 'waterfall')),
  CONSTRAINT projects_attributes_check CHECK ((JSON_TYPE(attributes) = 'ARRAY')),
  CONSTRAINT projects_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT projects_folder_id_fkey FOREIGN KEY (folder_id) REFERENCES project_folders(id) ON DELETE SET NULL,
  CONSTRAINT projects_phase_check CHECK (phase IN ('initiation', 'planning', 'execution', 'monitoring', 'closing')),
  PRIMARY KEY (id),
  CONSTRAINT projects_progress_check CHECK (((progress >= 0) AND (progress <= 100))),
  CONSTRAINT projects_status_check CHECK (status IN ('active', 'archived')),
  CONSTRAINT projects_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE assistant_conversations (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  user_id CHAR(36) NOT NULL,
  workspace_id CHAR(36) NOT NULL,
  project_id CHAR(36),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  PRIMARY KEY (id),
  CONSTRAINT assistant_conversations_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL,
  CONSTRAINT assistant_conversations_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT assistant_conversations_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE baselines (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  project_id CHAR(36) NOT NULL,
  number INT NOT NULL,
  name VARCHAR(255) NOT NULL,
  note TEXT NOT NULL DEFAULT (''),
  created_by CHAR(36),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT baselines_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT baselines_number_check CHECK ((number >= 0)),
  PRIMARY KEY (id),
  CONSTRAINT baselines_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT baselines_project_id_number_key UNIQUE (project_id, number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE key_results (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  objective_id CHAR(36) NOT NULL,
  title VARCHAR(500) NOT NULL,
  owner_id CHAR(36),
  kind VARCHAR(255) NOT NULL DEFAULT 'number',
  start_value DECIMAL(38,10) NOT NULL DEFAULT 0,
  target_value DECIMAL(38,10) NOT NULL DEFAULT 100,
  current_value DECIMAL(38,10) NOT NULL DEFAULT 0,
  unit VARCHAR(255) NOT NULL DEFAULT '',
  project_id CHAR(36),
  confidence VARCHAR(500) NOT NULL DEFAULT 'on_track',
  last_checkin_at DATETIME(6),
  position INT NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  cost DECIMAL(14,2),
  CONSTRAINT key_results_confidence_check CHECK (confidence IN ('on_track', 'at_risk', 'off_track')),
  CONSTRAINT key_results_cost_check CHECK (((cost IS NULL) OR (cost >= 0))),
  CONSTRAINT key_results_kind_check CHECK (kind IN ('number', 'project')),
  CONSTRAINT key_results_objective_id_fkey FOREIGN KEY (objective_id) REFERENCES objectives(id) ON DELETE CASCADE,
  CONSTRAINT key_results_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE SET NULL,
  PRIMARY KEY (id),
  CONSTRAINT key_results_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_covers (
  project_id CHAR(36) NOT NULL,
  content_type VARCHAR(500) NOT NULL,
  data LONGBLOB NOT NULL,
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_covers_content_type_check CHECK (content_type IN ('image/png', 'image/jpeg', 'image/webp')),
  PRIMARY KEY (project_id),
  CONSTRAINT project_covers_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_files (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  project_id CHAR(36) NOT NULL,
  filehub_id VARCHAR(255) NOT NULL,
  name VARCHAR(255) NOT NULL,
  content_type VARCHAR(500) NOT NULL,
  size_bytes BIGINT NOT NULL,
  uploaded_by CHAR(36),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_files_filehub_id_key UNIQUE (filehub_id),
  PRIMARY KEY (id),
  CONSTRAINT project_files_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_files_size_bytes_check CHECK ((size_bytes > 0)),
  CONSTRAINT project_files_uploaded_by_fkey FOREIGN KEY (uploaded_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_folder_placements (
  workspace_id CHAR(36) NOT NULL,
  project_id CHAR(36) NOT NULL,
  folder_id CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_folder_placements_folder_id_workspace_id_fkey FOREIGN KEY (folder_id, workspace_id) REFERENCES project_folders(id, workspace_id) ON DELETE CASCADE,
  PRIMARY KEY (workspace_id, project_id),
  CONSTRAINT project_folder_placements_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_folder_placements_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_invites (
  project_id CHAR(36) NOT NULL,
  matricula VARCHAR(255) NOT NULL,
  invited_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_invites_invited_by_fkey FOREIGN KEY (invited_by) REFERENCES users(id),
  PRIMARY KEY (project_id, matricula),
  CONSTRAINT project_invites_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_members (
  project_id CHAR(36) NOT NULL,
  user_id CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  roles JSON NOT NULL DEFAULT (JSON_ARRAY()),
  PRIMARY KEY (project_id, user_id),
  CONSTRAINT project_members_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_members_roles_check CHECK (JSON_CONTAINS(JSON_ARRAY('gp', 'po', 'an', 'as', 'ex', 'se', 'qa', 'ei'), roles)),
  CONSTRAINT project_members_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_phases (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  project_id CHAR(36) NOT NULL,
  name VARCHAR(255) NOT NULL,
  position INT NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  PRIMARY KEY (id),
  CONSTRAINT project_phases_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_risks (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  project_id CHAR(36) NOT NULL,
  number INT NOT NULL,
  kind VARCHAR(255) NOT NULL DEFAULT 'threat',
  title VARCHAR(500) NOT NULL,
  cause TEXT NOT NULL DEFAULT (''),
  effect TEXT NOT NULL DEFAULT (''),
  category VARCHAR(500) NOT NULL DEFAULT 'technical',
  probability SMALLINT NOT NULL,
  impact SMALLINT NOT NULL,
  score SMALLINT GENERATED ALWAYS AS ((probability * impact)) STORED,
  affects JSON NOT NULL DEFAULT (JSON_ARRAY()),
  strategy VARCHAR(500),
  response TEXT NOT NULL DEFAULT (''),
  contingency TEXT NOT NULL DEFAULT (''),
  trigger_signal TEXT NOT NULL DEFAULT (''),
  owner_id CHAR(36),
  response_due DATE,
  status VARCHAR(500) NOT NULL DEFAULT 'open',
  reviewed_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  version INT NOT NULL DEFAULT 1,
  created_by CHAR(36),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_risks_category_check CHECK (category IN ('technical', 'management', 'commercial', 'external')),
  CONSTRAINT project_risks_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT project_risks_impact_check CHECK (((impact >= 1) AND (impact <= 5))),
  CONSTRAINT project_risks_kind_check CHECK (kind IN ('threat', 'opportunity')),
  CONSTRAINT project_risks_number_check CHECK ((number > 0)),
  CONSTRAINT project_risks_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE SET NULL,
  PRIMARY KEY (id),
  CONSTRAINT project_risks_probability_check CHECK (((probability >= 1) AND (probability <= 5))),
  CONSTRAINT project_risks_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_risks_project_id_number_key UNIQUE (project_id, number),
  CONSTRAINT project_risks_status_check CHECK (status IN ('open', 'responding', 'occurred', 'closed')),
  CONSTRAINT project_risks_strategy_check CHECK (strategy IN ('escalate', 'avoid', 'transfer', 'mitigate', 'exploit', 'share', 'enhance', 'accept'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_shares (
  project_id CHAR(36) NOT NULL,
  unit VARCHAR(255) NOT NULL,
  from_unit VARCHAR(255) NOT NULL,
  shared_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  kind VARCHAR(255) NOT NULL DEFAULT 'up',
  CONSTRAINT project_shares_check CHECK ((unit <> from_unit)),
  CONSTRAINT project_shares_from_unit_fkey FOREIGN KEY (from_unit) REFERENCES org_units(sigla),
  CONSTRAINT project_shares_kind_check CHECK (kind IN ('up', 'direct')),
  PRIMARY KEY (project_id, unit, kind),
  CONSTRAINT project_shares_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_shares_shared_by_fkey FOREIGN KEY (shared_by) REFERENCES users(id),
  CONSTRAINT project_shares_unit_fkey FOREIGN KEY (unit) REFERENCES org_units(sigla)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_status_notes (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  project_id CHAR(36) NOT NULL,
  author_id CHAR(36) NOT NULL,
  state VARCHAR(500) NOT NULL,
  delay_reason TEXT NOT NULL DEFAULT (''),
  done TEXT NOT NULL DEFAULT (''),
  pending TEXT NOT NULL DEFAULT (''),
  blockers TEXT NOT NULL DEFAULT (''),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_status_notes_author_id_fkey FOREIGN KEY (author_id) REFERENCES users(id),
  PRIMARY KEY (id),
  CONSTRAINT project_status_notes_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_status_notes_state_check CHECK (state IN ('on_track', 'at_risk', 'late'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE project_terms (
  project_id CHAR(36) NOT NULL,
  kind VARCHAR(255) NOT NULL,
  content JSON NOT NULL DEFAULT (CAST('{}' AS JSON)),
  version INT NOT NULL DEFAULT 1,
  updated_by CHAR(36) NOT NULL,
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT project_terms_kind_check CHECK (kind IN ('tap', 'tep')),
  PRIMARY KEY (project_id, kind),
  CONSTRAINT project_terms_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT project_terms_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE sprints (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  project_id CHAR(36) NOT NULL,
  number INT NOT NULL,
  name VARCHAR(255) NOT NULL,
  goal TEXT NOT NULL DEFAULT (''),
  start_date DATE NOT NULL,
  end_date DATE NOT NULL,
  status VARCHAR(500) NOT NULL DEFAULT 'planned',
  capacity_minutes INT,
  summary JSON,
  started_at DATETIME(6),
  closed_at DATETIME(6),
  version INT NOT NULL DEFAULT 1,
  created_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT sprints_capacity_minutes_check CHECK (((capacity_minutes IS NULL) OR (capacity_minutes >= 0))),
  CONSTRAINT sprints_check CHECK ((end_date >= start_date)),
  CONSTRAINT sprints_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id),
  PRIMARY KEY (id),
  CONSTRAINT sprints_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT sprints_project_id_number_key UNIQUE (project_id, number),
  CONSTRAINT sprints_status_check CHECK (status IN ('planned', 'active', 'closed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE assistant_messages (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  conversation_id CHAR(36) NOT NULL,
  role VARCHAR(500) NOT NULL,
  content TEXT NOT NULL,
  links JSON NOT NULL DEFAULT (CAST('[]' AS JSON)),
  proposal_id CHAR(36),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  meta JSON NOT NULL DEFAULT (CAST('{}' AS JSON)),
  CONSTRAINT assistant_messages_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES assistant_conversations(id) ON DELETE CASCADE,
  PRIMARY KEY (id),
  CONSTRAINT assistant_messages_role_check CHECK (role IN ('user', 'assistant'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE assistant_proposals (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  conversation_id CHAR(36) NOT NULL,
  user_id CHAR(36) NOT NULL,
  workspace_id CHAR(36) NOT NULL,
  kind VARCHAR(255) NOT NULL,
  payload JSON NOT NULL,
  base_versions JSON NOT NULL DEFAULT (CAST('{}' AS JSON)),
  status VARCHAR(500) NOT NULL DEFAULT 'pending',
  idempotency_key VARCHAR(255) NOT NULL,
  result JSON,
  expires_at DATETIME(6) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  decided_at DATETIME(6),
  CONSTRAINT assistant_proposals_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES assistant_conversations(id) ON DELETE CASCADE,
  CONSTRAINT assistant_proposals_idempotency_key_key UNIQUE (idempotency_key),
  CONSTRAINT assistant_proposals_kind_check CHECK (kind IN ('create_tasks', 'apply_wbs', 'update_task', 'status_note', 'add_comment', 'actions')),
  PRIMARY KEY (id),
  CONSTRAINT assistant_proposals_status_check CHECK (status IN ('pending', 'confirmed', 'cancelled', 'expired', 'failed')),
  CONSTRAINT assistant_proposals_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT assistant_proposals_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE baseline_tasks (
  baseline_id CHAR(36) NOT NULL,
  task_id CHAR(36) NOT NULL,
  title VARCHAR(500) NOT NULL,
  phase VARCHAR(500),
  is_milestone TINYINT(1) NOT NULL DEFAULT 0,
  start_date DATE,
  due_date DATE NOT NULL,
  CONSTRAINT baseline_tasks_baseline_id_fkey FOREIGN KEY (baseline_id) REFERENCES baselines(id) ON DELETE CASCADE,
  PRIMARY KEY (baseline_id, task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE okr_checkins (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  key_result_id CHAR(36) NOT NULL,
  author_id CHAR(36),
  value DECIMAL(38,10) NOT NULL,
  progress INT NOT NULL,
  confidence VARCHAR(500) NOT NULL,
  note TEXT NOT NULL DEFAULT (''),
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT okr_checkins_author_id_fkey FOREIGN KEY (author_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT okr_checkins_confidence_check CHECK (confidence IN ('on_track', 'at_risk', 'off_track')),
  CONSTRAINT okr_checkins_key_result_id_fkey FOREIGN KEY (key_result_id) REFERENCES key_results(id) ON DELETE CASCADE,
  PRIMARY KEY (id),
  CONSTRAINT okr_checkins_progress_check CHECK (((progress >= 0) AND (progress <= 100)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE tasks (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  project_id CHAR(36),
  owner_id CHAR(36),
  title VARCHAR(500) NOT NULL,
  description TEXT NOT NULL DEFAULT (''),
  status VARCHAR(500) NOT NULL DEFAULT 'todo',
  priority VARCHAR(500) NOT NULL DEFAULT 'medium',
  assignee_id CHAR(36),
  due_date DATE,
  estimate_minutes INT,
  progress INT NOT NULL DEFAULT 0,
  phase VARCHAR(500),
  is_milestone TINYINT(1) NOT NULL DEFAULT 0,
  labels JSON NOT NULL DEFAULT (JSON_ARRAY()),
  position DOUBLE NOT NULL DEFAULT 0,
  version INT NOT NULL DEFAULT 1,
  created_by CHAR(36) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  completed_at DATETIME(6),
  parent_id CHAR(36),
  sprint_id CHAR(36),
  start_date DATE,
  CONSTRAINT tasks_assignee_id_fkey FOREIGN KEY (assignee_id) REFERENCES users(id),
  -- tasks_check: validado no serviço (MySQL não permite CHECK em coluna com ação de FK),
  CONSTRAINT tasks_created_by_fkey FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT tasks_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES users(id),
  CONSTRAINT tasks_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES tasks(id) ON DELETE SET NULL,
  -- tasks_parent_not_self: validado no serviço (MySQL não permite CHECK em coluna com ação de FK),
  PRIMARY KEY (id),
  CONSTRAINT tasks_priority_check CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
  CONSTRAINT tasks_progress_check CHECK (((progress >= 0) AND (progress <= 100))),
  CONSTRAINT tasks_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT tasks_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES sprints(id) ON DELETE SET NULL,
  CONSTRAINT tasks_start_not_after_due CHECK (((start_date IS NULL) OR (due_date IS NULL) OR (start_date <= due_date))),
  CONSTRAINT tasks_status_check CHECK (status IN ('todo', 'doing', 'blocked', 'done')),
  CONSTRAINT tasks_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE activity (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  workspace_id CHAR(36) NOT NULL,
  project_id CHAR(36),
  task_id CHAR(36),
  actor_id CHAR(36),
  kind VARCHAR(255) NOT NULL,
  data JSON NOT NULL DEFAULT (CAST('{}' AS JSON)),
  via VARCHAR(500) NOT NULL DEFAULT 'manual',
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  CONSTRAINT activity_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES users(id),
  PRIMARY KEY (id),
  CONSTRAINT activity_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT activity_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL,
  CONSTRAINT activity_via_check CHECK (via IN ('manual', 'assistant')),
  CONSTRAINT activity_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE sprint_task_log (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  sprint_id CHAR(36) NOT NULL,
  task_id CHAR(36) NOT NULL,
  added_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  removed_at DATETIME(6),
  PRIMARY KEY (id),
  CONSTRAINT sprint_task_log_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES sprints(id) ON DELETE CASCADE,
  CONSTRAINT sprint_task_log_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE task_comments (
  id CHAR(36) NOT NULL DEFAULT (UUID()),
  task_id CHAR(36) NOT NULL,
  author_id CHAR(36) NOT NULL,
  body TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
  edited_at DATETIME(6),
  CONSTRAINT task_comments_author_id_fkey FOREIGN KEY (author_id) REFERENCES users(id),
  CONSTRAINT task_comments_body_check CHECK (((char_length(body) >= 1) AND (char_length(body) <= 5000))),
  PRIMARY KEY (id),
  CONSTRAINT task_comments_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE task_dependencies (
  task_id CHAR(36) NOT NULL,
  depends_on_id CHAR(36) NOT NULL,
  -- task_dependencies_check: validado no serviço (MySQL não permite CHECK em coluna com ação de FK),
  CONSTRAINT task_dependencies_depends_on_id_fkey FOREIGN KEY (depends_on_id) REFERENCES tasks(id) ON DELETE CASCADE,
  PRIMARY KEY (task_id, depends_on_id),
  CONSTRAINT task_dependencies_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

-- Índices
CREATE INDEX activity_project_idx ON activity(project_id, created_at DESC);
CREATE INDEX assistant_conv_user_idx ON assistant_conversations(user_id, workspace_id, updated_at DESC);
CREATE INDEX assistant_msg_conv_idx ON assistant_messages(conversation_id, created_at);
CREATE INDEX assistant_usage_user_idx ON assistant_usage(user_id, created_at DESC);
CREATE INDEX key_results_objective_idx ON key_results(objective_id);
CREATE INDEX key_results_owner_idx ON key_results(owner_id);
CREATE INDEX objective_shares_unit_idx ON objective_shares(unit);
CREATE INDEX objectives_ws_period_idx ON objectives(workspace_id, period);
CREATE INDEX okr_checkins_kr_idx ON okr_checkins(key_result_id, created_at DESC);
CREATE INDEX project_files_project ON project_files(project_id, created_at DESC);
CREATE INDEX project_folder_placements_folder ON project_folder_placements(folder_id);
CREATE UNIQUE INDEX project_folders_name ON project_folders(workspace_id, name);
CREATE INDEX project_invites_matricula_idx ON project_invites(matricula);
CREATE UNIQUE INDEX project_phases_name ON project_phases(project_id, name);
CREATE INDEX project_shares_unit_idx ON project_shares(unit);
CREATE INDEX project_status_notes_idx ON project_status_notes(project_id, created_at DESC);
CREATE INDEX projects_folder ON projects(folder_id);
CREATE INDEX projects_ws_idx ON projects(workspace_id);
CREATE INDEX sessions_user_idx ON sessions(user_id);
CREATE UNIQUE INDEX sprint_task_log_open_idx ON sprint_task_log((CASE WHEN removed_at IS NULL THEN task_id END));
CREATE INDEX sprint_task_log_sprint_idx ON sprint_task_log(sprint_id);
CREATE UNIQUE INDEX sprints_one_active_idx ON sprints((CASE WHEN status = 'active' THEN project_id END));
CREATE INDEX task_comments_task_idx ON task_comments(task_id, created_at);
CREATE INDEX tasks_assignee_idx ON tasks(assignee_id);
CREATE INDEX tasks_due_idx ON tasks(due_date);
CREATE INDEX tasks_parent_idx ON tasks(parent_id);
CREATE INDEX tasks_project_idx ON tasks(project_id);
CREATE INDEX tasks_sprint_idx ON tasks(sprint_id);
CREATE INDEX tasks_ws_idx ON tasks(workspace_id);
CREATE INDEX workspace_members_user_idx ON workspace_members(user_id);
CREATE UNIQUE INDEX workspaces_allotment_uq ON workspaces(allotment);
CREATE UNIQUE INDEX workspaces_org_unit_uq ON workspaces(org_unit);
