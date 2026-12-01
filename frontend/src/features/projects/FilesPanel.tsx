import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileText, Trash2, Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Empty, ErrorBox, Loading, useToast } from "../../components/ui";
import { api } from "../../services/api";

export interface ProjectFile {
  id: string;
  name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
  uploaded_by: string | null;
  uploaded_by_name: string | null;
  can_delete: boolean;
}

interface FilesData {
  files: ProjectFile[];
  enabled: boolean;
  can_write: boolean;
  max_mb: number;
  accept: string[];
}

export function fmtSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB`;
}

const fileUrl = (projectId: string, fileId: string) => `/api/v1/projects/${projectId}/files/${fileId}`;

/** Aba Arquivos: documentos do projeto guardados no FileHub (com antivírus no envio). */
export function FilesPanel({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const inputRef = useRef<HTMLInputElement>(null);
  const [sending, setSending] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const key = ["files", projectId];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<FilesData>(`/projects/${projectId}/files`) });

  const upload = useMutation({
    // Um por vez: o FileHub passa cada arquivo no antivírus e limita pedidos por minuto.
    mutationFn: async (list: File[]) => {
      let ok = 0;
      for (const file of list) {
        setSending(file.name);
        try {
          await api.sendFile(`/projects/${projectId}/files`, file, { name: file.name });
          ok++;
        } catch (e) {
          toast(`${file.name}: ${(e as Error).message}`);
        }
      }
      return ok;
    },
    onSettled: () => {
      setSending(null);
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onSuccess: (ok) => {
      if (ok) toast(ok === 1 ? "Arquivo enviado" : `${ok} arquivos enviados`);
    },
  });

  const remove = useMutation({
    mutationFn: (f: ProjectFile) => api.del(`/projects/${projectId}/files/${f.id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ queryKey: ["project", projectId] });
      toast("Arquivo excluído");
    },
    onError: (e) => toast((e as Error).message),
  });

  if (q.isLoading) return <Loading />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  const canSend = d.enabled && d.can_write && !upload.isPending;

  const pick = (list: FileList | null) => {
    if (!list?.length) return;
    const tooBig = [...list].filter((f) => f.size > d.max_mb * 1024 * 1024);
    for (const f of tooBig) toast(`${f.name}: passa de ${d.max_mb} MB. Envie um arquivo menor.`);
    const ok = [...list].filter((f) => !tooBig.includes(f));
    if (ok.length) upload.mutate(ok);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (canSend) pick(e.dataTransfer.files);
  };

  return (
    <section
      className={`files-panel ${dragging ? "is-dragging" : ""}`}
      aria-label="Arquivos do projeto"
      onDragOver={(e) => {
        if (!canSend) return;
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <div className="set-head set-head-row">
        <div>
          <h2>Arquivos</h2>
          <p className="muted">
            {d.enabled
              ? `Documentos do projeto. Cada envio passa pelo antivírus. Até ${d.max_mb} MB por arquivo.`
              : "O armazenamento de arquivos ainda não foi configurado neste ambiente."}
          </p>
        </div>
        {d.enabled && d.can_write && (
          <>
            <input
              ref={inputRef}
              type="file"
              multiple
              hidden
              accept={d.accept.map((x) => `.${x}`).join(",")}
              aria-label="Escolher arquivos para enviar"
              onChange={(e) => {
                pick(e.target.files);
                e.target.value = "";
              }}
            />
            <button className="btn btn-primary btn-sm" disabled={!canSend} onClick={() => inputRef.current?.click()}>
              <Upload size={16} aria-hidden /> {upload.isPending ? "Enviando…" : "Enviar arquivos"}
            </button>
          </>
        )}
      </div>

      {sending && (
        <p className="files-sending" role="status">
          Enviando “{sending}” e verificando no antivírus…
        </p>
      )}

      {d.files.length === 0 ? (
        <Empty title="Nenhum arquivo ainda">
          {d.enabled && d.can_write ? `Envie ou arraste para cá atas, termos, planilhas e outros documentos (${d.accept.join(", ")}).` : "Quando a equipe enviar documentos, eles aparecem aqui."}
        </Empty>
      ) : (
        <ul className="set-list files-list">
          {d.files.map((f) => (
            <li key={f.id} className="set-item">
              <FileText size={18} aria-hidden className="files-icon" />
              <div className="set-item-main">
                <a href={fileUrl(projectId, f.id)} download={f.name} className="files-name">
                  {f.name}
                </a>
                <span className="muted">
                  {fmtSize(f.size_bytes)} · {f.uploaded_by_name ?? "pessoa removida"} · {new Date(f.created_at).toLocaleDateString("pt-BR")}
                </span>
              </div>
              <a className="btn btn-ghost btn-sm" href={fileUrl(projectId, f.id)} download={f.name} aria-label={`Baixar ${f.name}`}>
                <Download size={16} aria-hidden />
              </a>
              {f.can_delete && (
                <button
                  className="btn btn-ghost btn-sm"
                  aria-label={`Excluir ${f.name}`}
                  disabled={remove.isPending}
                  onClick={() => {
                    if (window.confirm(`Excluir “${f.name}” do projeto? Não dá para desfazer.`)) remove.mutate(f);
                  }}
                >
                  <Trash2 size={16} aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
