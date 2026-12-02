import { useMutation } from "@tanstack/react-query";
import { CalendarRange, CheckCircle2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Dialog, useToast } from "../../components/ui";
import { addDays } from "../../domain/work";
import { deliveryOf, fmtHours, tasksIn, type Sprint } from "../../domain/sprint";
import { fmtDate, type Task } from "../../domain/types";
import { api } from "../../services/api";
import { useInvalidateWork } from "../tasks/hooks";
import { TaskTags } from "../tasks/TaskParts";

/** Planejar uma sprint nova (sem `sprint`) ou editar uma existente. Datas ficam travadas depois do
 * início; o servidor recusa de qualquer forma. Campos vazios na criação usam a cadência do projeto. */
export function SprintDialog({ projectId, sprint, onClose }: { projectId: string; sprint?: Sprint; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidateWork();
  const [name, setName] = useState(sprint?.name ?? "");
  const [goal, setGoal] = useState(sprint?.goal ?? "");
  const [start, setStart] = useState(sprint?.start_date ?? "");
  const [end, setEnd] = useState(sprint?.end_date ?? "");
  const [hours, setHours] = useState(sprint?.capacity_minutes != null ? String(sprint.capacity_minutes / 60) : "");
  const locked = sprint?.status === "active";
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        goal: goal.trim(),
        capacity_minutes: hours === "" ? null : Math.round(Number(hours) * 60),
      };
      if (name.trim()) body.name = name.trim();
      if (!locked) {
        if (start) body.start_date = start;
        if (end) body.end_date = end;
      }
      return sprint
        ? api.patch<Sprint>(`/sprints/${sprint.id}`, { ...body, expected_version: sprint.version })
        : api.post<Sprint>(`/projects/${projectId}/sprints`, body);
    },
    onSuccess: () => {
      invalidate();
      toast(sprint ? "Sprint salva" : "Sprint planejada");
      onClose();
    },
    onError: (e) => toast((e as Error).message),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!save.isPending) save.mutate();
  };
  return (
    <Dialog title={sprint ? `Editar ${sprint.name}` : "Planejar sprint"} onClose={onClose}>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="sp-goal">Meta da sprint</label>
          <textarea id="sp-goal" data-autofocus className="textarea" rows={2} maxLength={500} value={goal} placeholder="Em uma frase: o que esta sprint entrega e por quê" aria-describedby="sp-goal-help" onChange={(e) => setGoal(e.target.value)} />
          <small id="sp-goal-help" className="muted">A meta é o compromisso da sprint. Se o escopo mudar no meio, ela continua valendo.</small>
        </div>
        <div className="field">
          <label htmlFor="sp-name">Nome</label>
          <input id="sp-name" className="input" maxLength={80} value={name} placeholder={sprint ? undefined : "Sprint N (automático)"} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="row">
          <div className="field grow">
            <label htmlFor="sp-start">Início</label>
            <input id="sp-start" type="date" className="input" value={start} disabled={locked} onChange={(e) => setStart(e.target.value)} />
          </div>
          <div className="field grow">
            <label htmlFor="sp-end">Fim</label>
            <input id="sp-end" type="date" className="input" value={end} min={start || undefined} disabled={locked} onChange={(e) => setEnd(e.target.value)} />
          </div>
        </div>
        {!sprint && !start && <p className="muted sprint-hint">Sem datas, a sprint começa depois da última e tem a mesma duração (2 semanas na primeira).</p>}
        {start && !end && !locked && (
          <p className="row sprint-hint">
            Duração:
            {[7, 14, 21].map((d) => (
              <button key={d} type="button" className="btn btn-ghost btn-sm" onClick={() => setEnd(addDays(start, d - 1))}>{d / 7} {d === 7 ? "semana" : "semanas"}</button>
            ))}
          </p>
        )}
        {locked && <p className="muted sprint-hint">As datas ficam fixas depois do início.</p>}
        <div className="field">
          <label htmlFor="sp-cap">Capacidade da equipe (horas)</label>
          <input id="sp-cap" type="number" min={0} step={1} className="input" value={hours} aria-describedby="sp-cap-help" onChange={(e) => setHours(e.target.value)} />
          <small id="sp-cap-help" className="muted">Horas que a equipe tem de fato para a sprint, já descontando férias, reuniões e rotina. A sprint compara com a soma das estimativas.</small>
        </div>
        <div className="row" style={{ marginTop: 16 }}>
          <button className="btn btn-primary" disabled={save.isPending}>{sprint ? "Salvar" : "Planejar"}</button>
          <button type="button" className="btn btn-line" onClick={onClose}>Cancelar</button>
        </div>
      </form>
    </Dialog>
  );
}

/** Encerramento é o momento da revisão: mostra o que foi entregue e pergunta o destino do resto. */
export function CloseSprintDialog({ sprint, next, tasks, onClose }: { sprint: Sprint; next?: Sprint; tasks: Task[]; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidateWork();
  const [carry, setCarry] = useState<"next" | "backlog">("next");
  const all = tasksIn(tasks, sprint.id, { includeDone: true });
  const open = all.filter((t) => t.status !== "done");
  const done = all.length - open.length;
  const close = useMutation({
    mutationFn: () => api.post<{ sprint: Sprint; next: Sprint | null }>(`/sprints/${sprint.id}/close`, { carry_to: carry }),
    onSuccess: (r) => {
      invalidate();
      toast(open.length && r.next ? `Sprint encerrada. ${open.length} tarefa(s) foram para a ${r.next.name}.` : "Sprint encerrada");
      onClose();
    },
    onError: (e) => toast((e as Error).message),
  });
  return (
    <Dialog title={`Encerrar ${sprint.name}`} onClose={onClose}>
      {sprint.goal && <p className="sprint-goal"><strong>Meta:</strong> {sprint.goal}</p>}
      <p>
        <strong>{done}</strong> de <strong>{all.length}</strong> tarefas concluídas
        {sprint.stats.minutes > 0 && <> · {fmtHours(sprint.stats.done_minutes)} de {fmtHours(sprint.stats.minutes)} estimadas</>}.
      </p>
      {open.length > 0 ? (
        <fieldset className="field sprint-carry">
          <legend className="label">Para onde vão as {open.length} tarefas não concluídas?</legend>
          <label className="row">
            <input type="radio" name="carry" checked={carry === "next"} onChange={() => setCarry("next")} />
            {next ? `Para a ${next.name} (${fmtDate(next.start_date)} a ${fmtDate(next.end_date)})` : "Para uma nova sprint, na mesma cadência"}
          </label>
          <label className="row">
            <input type="radio" name="carry" checked={carry === "backlog"} onChange={() => setCarry("backlog")} />
            De volta ao backlog, para repriorizar
          </label>
          <ul className="sprint-carry-list">
            {open.map((t) => <li key={t.id}>{t.title}</li>)}
          </ul>
        </fieldset>
      ) : (
        <p className="muted">Tudo concluído. Bom trabalho!</p>
      )}
      <p className="muted sprint-hint">As concluídas ficam registradas nesta sprint. O relatório não muda depois do encerramento.</p>
      <div className="row" style={{ marginTop: 16 }}>
        <button className="btn btn-primary" disabled={close.isPending} onClick={() => close.mutate()}>Encerrar sprint</button>
        <button type="button" className="btn btn-line" onClick={onClose}>Cancelar</button>
      </div>
    </Dialog>
  );
}

/** Relatório ampliado de uma sprint encerrada. Os números vêm do resumo gravado no encerramento
 * (não mudam); as listas de tarefas vêm do estado atual, porque as concluídas ficam na sprint. */
export function SprintDetailsDialog({ sprint: s, tasks, onOpen, onClose }: { sprint: Sprint; tasks: Task[]; onOpen: (id: string) => void; onClose: () => void }) {
  const sum = s.summary;
  if (!sum) return null;
  const { pct, scope } = deliveryOf(sum);
  const delivered = tasksIn(tasks, s.id, { includeDone: true }).filter((t) => t.status === "done");
  const byPerson = new Map<string, { name: string; tasks: number; minutes: number }>();
  for (const t of delivered) {
    const key = t.assignee_id ?? "";
    const p = byPerson.get(key) ?? { name: t.assignee_name ?? "Sem responsável", tasks: 0, minutes: 0 };
    p.tasks += 1;
    p.minutes += t.estimate_minutes ?? 0;
    byPerson.set(key, p);
  }
  const people = [...byPerson.values()].sort((a, b) => b.tasks - a.tasks || b.minutes - a.minutes);
  const early = sum.planned_end !== s.end_date;
  // Fecha o relatório antes de abrir a tarefa, para não empilhar dois diálogos.
  const open = (id: string) => (onClose(), onOpen(id));
  const hours = (m: number) => (m > 0 ? fmtHours(m) : "—");

  return (
    <Dialog title={`Relatório da ${s.name}`} onClose={onClose} className="sprint-details">
      <p className="task-meta">
        <CalendarRange size={14} aria-hidden /> {fmtDate(s.start_date)} a {fmtDate(s.end_date)} · {s.days_total} dias
        {early && <span className="badge">Encerrada antes do previsto ({fmtDate(sum.planned_end)})</span>}
      </p>
      {sum.goal ? <p className="sprint-goal"><strong>Meta:</strong> {sum.goal}</p> : <p className="sprint-goal missing">Sprint sem meta.</p>}

      <div className="sprint-delivery">
        <div className="okr-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`Entrega: ${pct}%`}>
          <span className="okr-bar-fill" style={{ width: `${pct}%` }} />
        </div>
        <span><strong>{pct}%</strong> entregue · {sum.done.tasks} de {scope} tarefas</span>
      </div>

      <table className="sprint-details-table">
        <caption className="label">Escopo</caption>
        <thead>
          <tr><th scope="col">Tarefas</th><th scope="col">Qtd.</th><th scope="col">Horas estimadas</th></tr>
        </thead>
        <tbody>
          <tr><th scope="row">Comprometidas no início</th><td>{sum.committed.tasks}</td><td>{hours(sum.committed.minutes)}</td></tr>
          <tr><th scope="row">Entraram no meio</th><td>{sum.added.tasks}</td><td>{hours(sum.added.minutes)}</td></tr>
          <tr><th scope="row">Retiradas</th><td>{sum.removed}</td><td>—</td></tr>
          <tr><th scope="row">Concluídas</th><td>{sum.done.tasks}</td><td>{hours(sum.done.minutes)}</td></tr>
          <tr><th scope="row">Não concluídas</th><td>{sum.not_done.tasks}</td><td>{hours(sum.not_done.minutes)}</td></tr>
        </tbody>
      </table>
      {(s.capacity_minutes != null || sum.unestimated > 0) && (
        <p className="muted sprint-hint">
          {s.capacity_minutes != null && <>Capacidade informada: {fmtHours(s.capacity_minutes)}{sum.done.minutes > 0 && s.capacity_minutes > 0 && <> · entregue {Math.round((sum.done.minutes / s.capacity_minutes) * 100)}% dela</>}. </>}
          {sum.unestimated > 0 && <>{sum.unestimated} tarefa(s) sem estimativa ficam fora das horas.</>}
        </p>
      )}

      <section className="sprint-details-section" aria-labelledby="sd-done">
        <h3 id="sd-done">Entregues <span className="badge">{delivered.length}</span></h3>
        {delivered.length === 0 ? (
          <p className="muted">Nenhuma tarefa concluída nesta sprint.</p>
        ) : (
          <ol className="sprint-list compact">
            {delivered.map((t) => (
              <li key={t.id} className={`sprint-item prio-${t.priority}`}>
                <div className="sprint-item-main">
                  <button className="title" onClick={() => open(t.id)}><CheckCircle2 size={14} aria-label="Concluída" /> {t.title}</button>
                  <div className="task-meta">
                    <TaskTags task={t} />
                    {t.estimate_minutes != null && <span>{fmtHours(t.estimate_minutes)}</span>}
                    {t.assignee_name && <span>{t.assignee_name}</span>}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      {sum.carried.items.length > 0 && (
        <section className="sprint-details-section" aria-labelledby="sd-carried">
          <h3 id="sd-carried">
            Não concluídas <span className="badge">{sum.carried.items.length}</span>
          </h3>
          <p className="muted sprint-hint">{sum.carried.to ? `Foram para a ${sum.carried.to}.` : "Voltaram ao backlog."}</p>
          <ul className="sprint-list compact">
            {sum.carried.items.map((i) => (
              <li key={i.id} className="sprint-item">
                <div className="sprint-item-main">
                  <button className="title" onClick={() => open(i.id)}>{i.title}</button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {people.length > 0 && (
        <section className="sprint-details-section" aria-labelledby="sd-people">
          <h3 id="sd-people">Entregas por pessoa</h3>
          <ul className="sprint-people">
            {people.map((p) => (
              <li key={p.name}>
                <span>{p.name}</span>
                <span className="muted">{p.tasks} tarefa(s){p.minutes > 0 && <> · {fmtHours(p.minutes)}</>}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Dialog>
  );
}
