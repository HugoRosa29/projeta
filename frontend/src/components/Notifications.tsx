import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSession } from "../app/session";
import { api } from "../services/api";

interface MyInvitation {
  id: string;
  role: string;
  expires_at: string;
  workspace_name: string;
  invited_by_name: string;
}

const ROLE_LABEL: Record<string, string> = { admin: "Gestor", manager: "Gerente de projeto", member: "Membro", viewer: "Leitor" };

/** Sino de notificações: hoje lista os convites de espaço enviados ao seu e-mail, para aceitar ou recusar. */
export function Notifications() {
  const { setWorkspaceId, refresh } = useSession();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const q = useQuery({
    queryKey: ["invitations", "mine"],
    queryFn: () => api.get<{ invitations: MyInvitation[] }>("/invitations/mine"),
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
  const items = q.data?.invitations ?? [];

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => (document.removeEventListener("mousedown", onDown), document.removeEventListener("keydown", onKey));
  }, [open]);

  const accept = useMutation({
    mutationFn: (id: string) => api.post<{ workspace_id: string }>(`/invitations/${id}/accept`),
    onSuccess: async (r) => {
      await refresh();
      await qc.invalidateQueries({ queryKey: ["invitations", "mine"] });
      setWorkspaceId(r.workspace_id);
      setOpen(false);
    },
  });
  const decline = useMutation({
    mutationFn: (id: string) => api.post<void>(`/invitations/${id}/decline`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["invitations", "mine"] }),
  });
  const error = (accept.error ?? decline.error) as Error | null;

  return (
    <div className="notif" ref={box}>
      <button type="button" className="icon-btn notif-btn" aria-label={items.length ? `Notificações (${items.length} pendentes)` : "Notificações"} aria-expanded={open} aria-haspopup="true" title="Notificações" onClick={() => setOpen((v) => !v)}>
        <Bell size={20} aria-hidden />
        {items.length > 0 && <span className="notif-dot" aria-hidden>{items.length > 9 ? "9+" : items.length}</span>}
      </button>
      {open && (
        <div className="notif-pop card" role="region" aria-label="Notificações">
          <h2 className="notif-title">Notificações</h2>
          {items.length === 0 && <p className="muted">Nada pendente por aqui.</p>}
          <ul className="notif-list">
            {items.map((i) => (
              <li key={i.id} className="notif-item">
                <p>
                  <strong>{i.invited_by_name}</strong> convidou você para o espaço <strong>{i.workspace_name}</strong> como {ROLE_LABEL[i.role] ?? i.role}.
                </p>
                <p className="muted notif-meta">Vale até {new Date(i.expires_at).toLocaleDateString("pt-BR")}</p>
                <div className="row">
                  <button className="btn btn-primary btn-sm" disabled={accept.isPending || decline.isPending} onClick={() => accept.mutate(i.id)}>Aceitar</button>
                  <button className="btn btn-line btn-sm" disabled={accept.isPending || decline.isPending} onClick={() => decline.mutate(i.id)}>Recusar</button>
                </div>
              </li>
            ))}
          </ul>
          {error && <p className="form-error" role="alert">{error.message}</p>}
        </div>
      )}
    </div>
  );
}
