-- Convite de espaço por matrícula (GIA): a pessoa pode ainda não ter conta, então o convite
-- guarda a matrícula e vale no primeiro login. Exatamente um dos dois destinos (e-mail ou
-- matrícula) identifica quem foi convidado.
ALTER TABLE invitations
  MODIFY COLUMN email VARCHAR(255) NULL,
  ADD COLUMN matricula VARCHAR(255) NULL AFTER email,
  ADD INDEX invitations_matricula_idx (matricula),
  ADD CONSTRAINT invitations_target_ck CHECK ((email IS NOT NULL) <> (matricula IS NOT NULL));
