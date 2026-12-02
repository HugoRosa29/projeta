import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Folder as FolderIcon, Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Dialog, ErrorBox, useToast } from "../../components/ui";
import type { Folder } from "../../domain/areas";
import { api } from "../../services/api";

export function useFolders(workspaceId: string) {
  return useQuery({
    queryKey: ["folders", workspaceId],
    queryFn: () => api.get<{ folders: Folder[]; can_manage: boolean }>(`/workspaces/${workspaceId}/folders`),
  });
}

/** O mínimo de um projeto para organizá-lo: serve à linha do portfólio e ao projeto da lista. */
export interface Fileable {
  id: string;
  name: string;
  folder_id?: string | null;
  shared_from?: string | null;
}

export function useFolderMutations(workspaceId: string) {
  const qc = useQueryClient();
  // A pasta muda o panorama, a tela de projetos e a contagem das pastas: as três se renovam.
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["folders", workspaceId] });
    qc.invalidateQueries({ queryKey: ["portfolio", workspaceId] });
    qc.invalidateQueries({ queryKey: ["projects", workspaceId] });
  };
  return {
    create: useMutation({ mutationFn: (name: string) => api.post<Folder>(`/workspaces/${workspaceId}/folders`, { name }), onSuccess: refresh }),
    rename: useMutation({ mutationFn: ({ id, name }: { id: string; name: string }) => api.patch<Folder>(`/folders/${id}`, { name }), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: string) => api.del<void>(`/folders/${id}`), onSuccess: refresh }),
    move: useMutation({
      // O espaço vai junto: num projeto recebido, a pasta é a deste espaço, não a do dono.
      mutationFn: ({ project, folder }: { project: string; folder: string | null }) =>
        api.put(`/projects/${project}/folder`, { folder_id: folder, workspace_id: workspaceId }),
      onSuccess: refresh,
    }),
  };
}

/** Organiza em pastas os projetos do espaço e os recebidos de outras áreas. Só aparece para quem pode (`can_manage`),
 *  mas quem decide é o servidor: cada ação é validada lá. */
export function FolderDialog({ workspaceId, folders, rows, onClose }: { workspaceId: string; folders: Folder[]; rows: Fileable[]; onClose: () => void }) {
  const toast = useToast();
  const m = useFolderMutations(workspaceId);
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  // Ao abrir a edição de um nome, o foco vai para o campo; ao fechar, nada a fazer.
  const renameRef = useRef<HTMLInputElement>(null);
  useEffect(() => renameRef.current?.focus(), [editing?.id]);
  const [query, setQuery] = useState("");
  const groups = groupRows(rows, query);
  const error = m.create.error ?? m.rename.error ?? m.remove.error ?? m.move.error;

  const create = (e: FormEvent) => {
    e.preventDefault();
    m.create.mutate(name, { onSuccess: (f) => (setName(""), toast(`Pasta “${f.name}” criada.`)) });
  };
  const rename = (e: FormEvent) => {
    e.preventDefault();
    if (editing) m.rename.mutate(editing, { onSuccess: () => setEditing(null) });
  };

  return (
    <Dialog title="Pastas de projetos" onClose={onClose} className="fd-dialog">
      <p className="muted fd-intro">
        Cada pasta vira um bloco no panorama. A organização vale só para a visão deste espaço: não muda quem vê ou edita os projetos.
      </p>
      {error && <ErrorBox error={error} />}

      <section className="fd-section" aria-labelledby="fd-h-folders">
        <h3 id="fd-h-folders" className="fd-sub">Pastas</h3>
        <form className="fd-new" onSubmit={create}>
          <label htmlFor="fd-name" className="sr-only">Nome da nova pasta</label>
          <input id="fd-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Nova pasta (ex.: ERP, Imóveis)" maxLength={60} data-autofocus />
          <button className="btn btn-sm fd-create" disabled={!name.trim() || m.create.isPending}><Plus size={14} aria-hidden /> Criar</button>
        </form>

        {folders.length > 0 ? (
          <ul className="fd-folders" aria-label="Pastas">
            {folders.map((f) => (
              <li key={f.id} className="fd-folder">
                {editing?.id === f.id ? (
                  <form className="fd-rename" onSubmit={rename}>
                    <label htmlFor={`fd-r-${f.id}`} className="sr-only">Novo nome de {f.name}</label>
                    <input id={`fd-r-${f.id}`} className="input" value={editing.name} onChange={(e) => setEditing({ id: f.id, name: e.target.value })} maxLength={60} ref={renameRef} />
                    <button className="btn btn-sm" aria-label="Salvar nome" disabled={!editing.name.trim()}><Check size={14} aria-hidden /></button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancelar</button>
                  </form>
                ) : confirm === f.id ? (
                  <>
                    <span className="fd-folder-name">Excluir “{f.name}”? Os projetos ficam sem pasta.</span>
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => m.remove.mutate(f.id, { onSuccess: () => setConfirm(null) })}>Excluir pasta</button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirm(null)}>Manter</button>
                  </>
                ) : (
                  <>
                    <FolderIcon size={15} aria-hidden className="fd-folder-icon" />
                    <strong className="fd-folder-name">{f.name}</strong>
                    <span className="fd-count">{f.project_count} {f.project_count === 1 ? "projeto" : "projetos"}</span>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing({ id: f.id, name: f.name })} aria-label={`Renomear ${f.name}`} title="Renomear"><Pencil size={14} aria-hidden /></button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirm(f.id)} aria-label={`Excluir ${f.name}`} title="Excluir (os projetos ficam sem pasta)"><Trash2 size={14} aria-hidden /></button>
                  </>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted fd-empty">Nenhuma pasta ainda. Crie a primeira para distribuir os projetos.</p>
        )}
      </section>

      {folders.length > 0 && rows.length > 0 && (
        <section className="fd-section" aria-labelledby="fd-h-projects">
          <div className="fd-head">
            <h3 id="fd-h-projects" className="fd-sub">Projetos</h3>
            {rows.length > 8 && (
              <>
                <label htmlFor="fd-q" className="sr-only">Buscar projeto</label>
                <input id="fd-q" type="search" className="input fd-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar projeto" />
              </>
            )}
          </div>
          <div className="fd-scroll">
            {groups.map((g) => (
              <FileList key={g.title} title={g.title} rows={g.rows} folders={folders} onMove={(project, folder) => m.move.mutate({ project, folder })} />
            ))}
            {!groups.length && <p className="muted fd-empty">Nenhum projeto com “{query}”.</p>}
          </div>
        </section>
      )}
    </Dialog>
  );
}

/** Projetos do setor primeiro; recebidos em um grupo por área de origem — o nome da área vira cabeçalho, não selo em cada linha. */
function groupRows(rows: Fileable[], query: string): { title: string; rows: Fileable[] }[] {
  const q = query.trim().toLocaleLowerCase("pt-BR");
  const visible = rows
    .filter((r) => !q || r.name.toLocaleLowerCase("pt-BR").includes(q))
    .sort((a, b) => a.name.localeCompare(b.name, "pt-BR"));
  const own = visible.filter((r) => !r.shared_from);
  const areas = [...new Set(visible.filter((r) => r.shared_from).map((r) => r.shared_from!))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  return [
    ...(own.length ? [{ title: "Do setor", rows: own }] : []),
    ...areas.map((a) => ({ title: `Recebidos de ${a}`, rows: visible.filter((r) => r.shared_from === a) })),
  ];
}

function FileList({ title, rows, folders, onMove }: { title: string; rows: Fileable[]; folders: Folder[]; onMove: (project: string, folder: string | null) => void }) {
  return (
    <div className="fd-group">
      <h4 className="fd-group-title">{title} <span className="fd-count">{rows.length}</span></h4>
      <ul className="fd-projects" aria-label={title}>
        {rows.map((r) => (
          <li key={r.id} className="fd-project">
            <label htmlFor={`fd-p-${r.id}`} title={r.name}>{r.name}</label>
            <select
              id={`fd-p-${r.id}`}
              className={`input pn-select${r.folder_id ? " fd-filed" : ""}`}
              value={r.folder_id ?? ""}
              onChange={(e) => onMove(r.id, e.target.value || null)}
            >
              <option value="">Sem pasta</option>
              {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </li>
        ))}
      </ul>
    </div>
  );
}
