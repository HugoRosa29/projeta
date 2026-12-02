-- Convite de espaço por matrícula (GIA): a pessoa pode ainda não ter conta, então o convite
-- guarda a matrícula e vale no primeiro login. Exatamente um dos dois destinos (e-mail ou
-- matrícula) identifica quem foi convidado.
ALTER TABLE invitations
  ALTER COLUMN email DROP NOT NULL,
  ADD COLUMN matricula text,
  ADD CONSTRAINT invitations_target_ck CHECK ((email IS NOT NULL) <> (matricula IS NOT NULL));
CREATE INDEX invitations_matricula_idx ON invitations (matricula);
