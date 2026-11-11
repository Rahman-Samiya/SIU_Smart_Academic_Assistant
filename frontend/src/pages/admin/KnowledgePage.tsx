import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookOpen, FilePlus2, Pencil, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, errorMessage } from "@/api/client";
import {
  KB_CATEGORIES, useChatStatus, useKnowledge, type KBCategory, type KBSearch, type KnowledgeDetail, type KnowledgeDoc,
} from "@/api/chat";
import { Badge, EmptyState, ErrorState, PageHeader, Panel } from "@/components/ui";
import { Field, Select, inputClass } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";
import { DataTable } from "@/components/ui/table";
import { shortDate } from "@/lib/format";

const CAT_LABEL: Record<KBCategory, string> = {
  academic: "Academic", exams: "Exams", attendance: "Attendance", fees: "Fees & payments", admission: "Admission",
  facilities: "Facilities", portal: "Portal help", general: "General",
};

interface Draft { id?: number; title: string; category: KBCategory; body: string; is_published: boolean; source_name?: string | null }

export default function KnowledgePage() {
  const qc = useQueryClient();
  const docs = useKnowledge();
  const status = useChatStatus();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<KnowledgeDoc | null>(null);
  const file = useRef<HTMLInputElement>(null);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["kb"] });
    qc.invalidateQueries({ queryKey: ["chat", "status"] });
  };
  const open = useMutation({
    mutationFn: async (id: number) => (await api.get<KnowledgeDetail>(`/admin/knowledge/${id}`)).data,
    onSuccess: (d) => setDraft({ id: d.id, title: d.title, category: d.category, body: d.body, is_published: d.is_published, source_name: d.source_name }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const extract = useMutation({
    mutationFn: async (f: File) => {
      const form = new FormData();
      form.append("file", f);
      return (await api.post<{ title: string; body: string; pages: number; chars: number }>("/admin/knowledge/extract", form, { timeout: 60_000 })).data;
    },
    onSuccess: (d, f) => {
      setDraft({ title: d.title, category: "general", body: d.body, is_published: true, source_name: f.name });
      toast.success(`Read ${d.chars.toLocaleString()} characters from ${d.pages} page${d.pages > 1 ? "s" : ""}. Check the text, then save.`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.delete(`/admin/knowledge/${id}`),
    onSuccess: () => { setDeleting(null); refresh(); toast.success("Document deleted."); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const toggle = useMutation({
    mutationFn: (d: KnowledgeDoc) => api.patch(`/admin/knowledge/${d.id}`, { is_published: !d.is_published }),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Assistant"
        title="Knowledge base"
        description="The documents the assistant answers rules and procedures from: handbooks, exam rules, FAQs. Schedules, seats and duties come from live data and don't need documents."
        actions={<>
          <input ref={file} type="file" accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown" className="hidden"
                 onChange={(e) => { const f = e.target.files?.[0]; if (f) extract.mutate(f); e.target.value = ""; }} />
          <Button variant="secondary" onClick={() => file.current?.click()} disabled={extract.isPending}>
            <Upload size={16} /> {extract.isPending ? "Reading…" : "Upload PDF / text"}
          </Button>
          <Button onClick={() => setDraft({ title: "", category: "general", body: "", is_published: true })}>
            <FilePlus2 size={16} /> Add document
          </Button>
        </>}
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_22rem]">
        <Panel title="Documents" meta={docs.data ? `${docs.data.length}` : undefined}>
          {docs.error ? <ErrorState error={docs.error} onRetry={() => docs.refetch()} /> : (
            <DataTable
              rows={docs.data} loading={docs.isLoading} rowKey={(d) => d.id} minWidth={620}
              empty={<EmptyState icon={<BookOpen size={26} />} title="No documents yet">Add the student handbook, exam rules or an FAQ.</EmptyState>}
              columns={[
                { key: "title", header: "Document", render: (d) => (
                  <div className="flex flex-col gap-1">
                    <button onClick={() => open.mutate(d.id)} className="text-left font-semibold hover:text-brand-sky">{d.title}</button>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone="sky">{CAT_LABEL[d.category] ?? d.category}</Badge>
                      {d.source_name?.startsWith("Demo") && <Badge tone="sun">Demo: replace</Badge>}
                    </div>
                  </div>
                ) },
                { key: "size", header: "Size", render: (d) => <span className="font-mono text-xs text-muted">{d.chunks} parts · {(d.chars / 1000).toFixed(1)}k chars</span> },
                { key: "pub", header: "Used by assistant", render: (d) => (
                  <label className="inline-flex cursor-pointer items-center gap-2 text-sm">
                    <input type="checkbox" checked={d.is_published} onChange={() => toggle.mutate(d)} className="h-4 w-4 accent-[rgb(var(--green))]" />
                    {d.is_published ? "Yes" : "No"}
                  </label>
                ) },
                { key: "updated", header: "Updated", render: (d) => <span className="text-xs text-muted">{shortDate(d.updated_at)}</span> },
                { key: "actions", header: <span className="sr-only">Actions</span>, className: "text-right", render: (d) => (
                  <div className="flex justify-end gap-1">
                    <button onClick={() => open.mutate(d.id)} className="rounded p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label={`Edit ${d.title}`}><Pencil size={15} /></button>
                    <button onClick={() => setDeleting(d)} className="rounded p-1.5 text-muted hover:bg-sunken hover:text-danger" aria-label={`Delete ${d.title}`}><Trash2 size={15} /></button>
                  </div>
                ) },
              ]}
            />
          )}
        </Panel>

        <div className="flex flex-col gap-4">
          <IndexPanel status={status.data?.vector} onDone={refresh} />
          <TryPanel />
        </div>
      </div>

      {draft && <DocDialog draft={draft} onClose={() => setDraft(null)} onSaved={() => { setDraft(null); refresh(); }} />}
      <ConfirmDialog open={deleting !== null} onCancel={() => setDeleting(null)} title={`Delete “${deleting?.title}”?`}
                     message="The assistant stops using it straight away." confirmLabel="Delete" tone="danger"
                     busy={remove.isPending} onConfirm={() => deleting && remove.mutate(deleting.id)} />
    </div>
  );
}

function IndexPanel({ status, onDone }: { status?: { enabled: boolean; ready: boolean; loading: boolean; chunks: number; error: string | null; model: string }; onDone: () => void }) {
  const rebuild = useMutation({
    mutationFn: async () => (await api.post<{ total: number }>("/admin/knowledge/reindex", null, { timeout: 300_000 })).data,
    onSuccess: (d) => { toast.success(`Search index rebuilt: ${d.total} parts.`); onDone(); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  let state = "Keyword search only";
  let tone: "green" | "sun" | "neutral" | "danger" = "neutral";
  if (status?.enabled) {
    if (status.error) { state = "Error"; tone = "danger"; }
    else if (status.ready) { state = "Ready"; tone = "green"; }
    else { state = "Loading model"; tone = "sun"; }
  }
  return (
    <Panel title="Smart search" meta={state}>
      <p className="text-sm text-muted">
        {status?.enabled
          ? <>Questions are matched by meaning as well as keywords, so a Bangla question finds an English rule. <Badge tone={tone}>{state}</Badge></>
          : <>Vector search is off (<code className="font-mono text-xs">RAG_VECTOR=false</code>), so the assistant matches keywords. Bangla and Banglish words are translated to English search terms.</>}
      </p>
      {status?.enabled && (
        <>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            <dt className="text-muted">Indexed parts</dt><dd className="font-mono">{status.chunks}</dd>
            <dt className="text-muted">Model</dt><dd className="break-all font-mono text-xs">{status.model.split("/").pop()}</dd>
          </dl>
          {status.error && <p className="text-xs text-danger">{status.error}</p>}
          <Button variant="secondary" size="sm" className="self-start" onClick={() => rebuild.mutate()} disabled={rebuild.isPending || status.loading}>
            <RefreshCw size={14} className={rebuild.isPending ? "animate-spin" : ""} /> {rebuild.isPending ? "Rebuilding…" : "Rebuild index"}
          </Button>
        </>
      )}
    </Panel>
  );
}

function TryPanel() {
  const [q, setQ] = useState("");
  const search = useMutation({
    mutationFn: async (text: string) => (await api.get<KBSearch>("/admin/knowledge/search", { params: { q: text } })).data,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const via = { keyword: "Keywords", vector: "Meaning", both: "Both" } as const;
  return (
    <Panel title="Test a question">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 2) search.mutate(q.trim()); }}>
        <label htmlFor="kb-try" className="sr-only">Question</label>
        <input id="kb-try" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. exam miss korle ki korbo?" className={inputClass} />
        <Button type="submit" variant="secondary" aria-label="Search" disabled={search.isPending} className="w-10 !px-0"><Search size={16} /></Button>
      </form>
      {search.data && (
        search.data.hits.length === 0
          ? <p className="text-sm text-muted">Nothing found. The assistant would say it doesn't know and point to the office.</p>
          : <ol className="flex flex-col gap-3">
              {search.data.hits.map((h, i) => (
                <li key={h.chunk_id} className="flex flex-col gap-1 text-sm">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-xs text-muted">{i + 1}.</span>
                    <span className="font-semibold">{h.title}</span>
                    <Badge tone={h.via === "both" ? "green" : "neutral"}>{via[h.via]}</Badge>
                  </div>
                  {h.heading && <span className="text-xs font-semibold text-muted">{h.heading}</span>}
                  <span className="line-clamp-3 text-xs text-muted">{h.content}</span>
                </li>
              ))}
            </ol>
      )}
    </Panel>
  );
}

function DocDialog({ draft, onClose, onSaved }: { draft: Draft; onClose: () => void; onSaved: () => void }) {
  const [d, setD] = useState(draft);
  const save = useMutation({
    mutationFn: () => d.id
      ? api.patch(`/admin/knowledge/${d.id}`, { title: d.title, category: d.category, body: d.body, is_published: d.is_published })
      : api.post("/admin/knowledge", { title: d.title, category: d.category, body: d.body, is_published: d.is_published, source_name: d.source_name ?? null }),
    onSuccess: () => { toast.success(d.id ? "Document saved." : "Document added."); onSaved(); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const valid = d.title.trim().length >= 3 && d.body.trim().length >= 20;
  return (
    <Modal open onClose={onClose} size="xl" title={d.id ? "Edit document" : "Add document"}
           description="Short headings and one topic per paragraph help the assistant find the right part. An FAQ line ending in “?” is kept with its answer."
           footer={<>
             <Button variant="secondary" onClick={onClose}>Cancel</Button>
             <Button onClick={() => save.mutate()} disabled={!valid || save.isPending}>{save.isPending ? "Saving…" : "Save"}</Button>
           </>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_14rem]">
        <Field id="kb-title" label="Title" required>
          <input id="kb-title" value={d.title} maxLength={200} onChange={(e) => setD({ ...d, title: e.target.value })} className={inputClass} />
        </Field>
        <Field id="kb-cat" label="Category">
          <Select id="kb-cat" value={d.category} onChange={(v) => setD({ ...d, category: v as KBCategory })}
                  options={KB_CATEGORIES.map((c) => ({ value: c, label: CAT_LABEL[c] }))} />
        </Field>
        <Field id="kb-body" label="Text" required className="sm:col-span-2"
               hint={<span className="font-mono">{d.body.length.toLocaleString()} characters{d.source_name ? ` · from ${d.source_name}` : ""}</span>}>
          <textarea id="kb-body" value={d.body} onChange={(e) => setD({ ...d, body: e.target.value })} rows={16}
                    className={`${inputClass} h-auto min-h-[16rem] py-2 leading-relaxed`} />
        </Field>
        <label className="inline-flex items-center gap-2 text-sm sm:col-span-2">
          <input type="checkbox" checked={d.is_published} onChange={(e) => setD({ ...d, is_published: e.target.checked })} className="h-4 w-4" />
          The assistant may use this document
        </label>
      </div>
    </Modal>
  );
}
