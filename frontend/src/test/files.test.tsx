import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { FilesPanel, fmtSize, type ProjectFile } from "../features/projects/FilesPanel";
import { api } from "../services/api";

afterEach(() => vi.restoreAllMocks());

const file: ProjectFile = { id: "f1", name: "Ata.pdf", content_type: "application/pdf", size_bytes: 2048, created_at: "2026-11-20T12:00:00Z", uploaded_by: "u1", uploaded_by_name: "Ana", can_delete: true };
const base = { files: [file], enabled: true, can_write: true, max_mb: 20, accept: ["pdf", "docx"] };

function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><FilesPanel projectId="p1" /></QueryClientProvider>);
}

it("lista com link de download pelo PROJETA e envia pelo servidor", async () => {
  vi.spyOn(api, "get").mockResolvedValue(base);
  const send = vi.spyOn(api, "sendFile").mockResolvedValue({});
  const user = userEvent.setup();
  show();
  const link = await screen.findByRole("link", { name: "Ata.pdf" });
  expect(link).toHaveAttribute("href", "/api/v1/projects/p1/files/f1");
  expect(screen.getByText(/2 KB · Ana/)).toBeInTheDocument();
  const doc = new File(["%PDF-1.7"], "Termo.pdf", { type: "application/pdf" });
  await user.upload(screen.getByLabelText("Escolher arquivos para enviar"), doc);
  expect(send).toHaveBeenCalledWith("/projects/p1/files", doc, { name: "Termo.pdf" });
});

it("sem permissão de escrita não mostra envio nem exclusão", async () => {
  vi.spyOn(api, "get").mockResolvedValue({ ...base, can_write: false, files: [{ ...file, can_delete: false }] });
  show();
  await screen.findByRole("link", { name: "Ata.pdf" });
  expect(screen.queryByRole("button", { name: /Enviar arquivos/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Excluir Ata.pdf" })).not.toBeInTheDocument();
});

it("avisa quando o FileHub não está configurado", async () => {
  vi.spyOn(api, "get").mockResolvedValue({ ...base, enabled: false, files: [] });
  show();
  expect(await screen.findByText(/ainda não foi configurado/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Enviar arquivos/ })).not.toBeInTheDocument();
});

it("formata tamanhos", () => {
  expect(fmtSize(500)).toBe("500 B");
  expect(fmtSize(1536)).toBe("2 KB");
  expect(fmtSize(5 * 1024 * 1024)).toBe("5 MB");
});
