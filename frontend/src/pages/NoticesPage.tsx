import {
  CalendarClock, Download, ExternalLink, FileText, Link2, Megaphone, Paperclip, Pencil, Pin, Plus, Send, Trash2, Upload,
} from "lucide-react";
import { useMemo, useState } from "react";
import { api, errorMessage } from "@/api/client";
import {
  fileSize, useAction, useAudiences, useManagedNotices, useMaterials, useNoticeFeed, type MaterialItem,
} from "@/api/engagement";
import { downloadFile } from "@/api/routine";
import type { Notice, Role } from "@/api/types";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass, SearchInput, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";
import { Pagination, Tabs } from "@/components/ui/table";
import { shortDate } from "@/lib/format";
import { useQueryClient } from "@tanstack/react-query";

const STATE_TONE = { draft: "neutral", scheduled: "sky", live: "green", expired: "neutral" } as const;

/** Notices for everyone; posting for admins (any audience) and teachers (their course sections);
 * course materials for teachers and students. */
export default function NoticesPage({ role }: { role: Role }) {
  const tabs = role === "admin"
    ? [{ key: "manage", label: "Notice board" }]
    : role === "teacher"
      ? [{ key: "feed", label: "Notices" }, { key: "manage", label: "My notices" }, { key: "materials", label: "Materials" }]
      : [{ key: "feed", label: "Notices" }, { key: "materials", label: "Materials" }];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={role === "admin" ? "Content" : role === "teacher" ? "Class" : "Campus"}
        title={role === "admin" ? "Notice board" : role === "teacher" ? "Notices & materials" : "Notices"}
        description={role === "admin"
          ? "Post to everyone, a department, a batch, a section or a course section. Everyone in the audience gets a notification when it goes live."
          : role === "teacher"
            ? "Post notices to your course sections and share lecture notes, slides and links with your students."
            : "Notices for you, and the materials your teachers share."}
      />
      {role === "admin" ? <Manage role={role} /> : (
        <Tabs tabs={tabs}>
          {(t) => (t === "feed" ? <Feed /> : t === "manage" ? <Manage role={role} /> : <Materials role={role} />)}
        </Tabs>
      )}
    </div>
  );
}

function when(n: Notice) {
  if (n.state === "draft") return "Draft";
  if (n.state === "scheduled") return `Scheduled for ${localDateTime(n.published_at)}`;
  return shortDate(n.published_at);
}

function localDateTime(iso: string | null | undefined) {
  if (!iso) return "";
  return new Date(/[zZ]$/.test(iso) ? iso : `${iso}Z`).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function NoticeCard({ n, actions }: { n: Notice; actions?: React.ReactNode }) {
  return (
    <li className="flex flex-col gap-2 py-4 first:pt-0 last:pb-0">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {n.is_pinned && <Pin size={14} className="text-brand-sun" aria-label="Pinned" />}
            <h3 className="font-semibold">{n.title}</h3>
            {n.state && n.state !== "live" && <Badge tone={STATE_TONE[n.state]}>{n.state}</Badge>}
          </div>
          <p className="mt-1 whitespace-pre-line text-sm text-muted">{n.body}</p>
        </div>
        {actions && <div className="flex shrink-0 gap-1">{actions}</div>}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <Badge>{n.target_label ?? n.target_type}</Badge>
        {n.author && <span>{n.author}</span>}
        <span className="font-mono">{when(n)}</span>
        {n.expires_at && <span className="font-mono">· until {localDateTime(n.expires_at)}</span>}
      </div>
    </li>
  );
}

/* ------------------------------------------------------------------- Feed --- */

function Feed() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const feed = useNoticeFeed(q, page);
  return (
    <Panel title="Notices for you" meta={feed.data ? `${feed.data.total}` : undefined}>
      <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Search notices" />
      {feed.error ? <ErrorState error={feed.error} onRetry={() => feed.refetch()} /> : !feed.data ? <Skeleton className="h-40" /> :
        feed.data.items.length === 0 ? (
          <EmptyState icon={<Megaphone size={28} />} title={q ? "No notices match" : "No notices right now"} />
        ) : (
          <>
            <ul className="flex flex-col divide-y divide-line">{feed.data.items.map((n) => <NoticeCard key={n.id} n={n} />)}</ul>
            <Pagination page={page} pageSize={feed.data.page_size} total={feed.data.total} onPage={setPage} />
          </>
        )}
    </Panel>
  );
}

/* ----------------------------------------------------------------- Manage --- */

function Manage({ role }: { role: Role }) {
  const [state, setState] = useState("");
  const list = useManagedNotices(state);
  const [editing, setEditing] = useState<Notice | "new" | null>(null);
  const [deleting, setDeleting] = useState<Notice | null>(null);
  const remove = useAction<number>("delete", (id) => `/notices/${id}`);
  return (
    <Panel title={role === "admin" ? "All notices" : "Notices you posted"}>
      <div className="flex flex-wrap items-center gap-2">
        <Select id="n-state" aria-label="Show" value={state} onChange={setState} className="w-44" placeholder="All"
                options={[{ value: "live", label: "Live" }, { value: "scheduled", label: "Scheduled" }, { value: "draft", label: "Drafts" }, { value: "expired", label: "Expired" }]} />
        <Button className="ml-auto" onClick={() => setEditing("new")}><Plus size={16} /> New notice</Button>
      </div>
      {list.error ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : !list.data ? <Skeleton className="h-40" /> :
        list.data.length === 0 ? (
          <EmptyState icon={<Megaphone size={28} />} title="No notices here">Post one with “New notice”.</EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {list.data.map((n) => (
              <NoticeCard key={n.id} n={n} actions={n.can_edit && (
                <>
                  <button className="rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink" aria-label={`Edit ${n.title}`} onClick={() => setEditing(n)}><Pencil size={15} /></button>
                  <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger" aria-label={`Delete ${n.title}`} onClick={() => setDeleting(n)}><Trash2 size={15} /></button>
                </>
              )} />
            ))}
          </ul>
        )}
      {editing && <Composer role={role} notice={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog open={!!deleting} title="Delete this notice?" tone="danger" confirmLabel="Delete" busy={remove.isPending}
                     message={deleting ? `“${deleting.title}” is removed for everyone.` : ""} onCancel={() => setDeleting(null)}
                     onConfirm={() => deleting && remove.mutate(deleting.id, { onSuccess: () => { setDeleting(null); toast.success("Notice deleted."); }, onError: (e) => toast.error(errorMessage(e)) })} />
    </Panel>
  );
}

/** datetime-local value (local time) -> naive UTC ISO, the API's format. */
const toUtc = (local: string) => (local ? new Date(local).toISOString().slice(0, 19) : null);

function Composer({ role, notice, onClose }: { role: Role; notice: Notice | null; onClose: () => void }) {
  const audiences = useAudiences();
  const [title, setTitle] = useState(notice?.title ?? "");
  const [body, setBody] = useState(notice?.body ?? "");
  const [audience, setAudience] = useState("");
  const [pinned, setPinned] = useState(notice?.is_pinned ?? false);
  const [mode, setMode] = useState<"now" | "schedule" | "draft">("now");
  const [at, setAt] = useState("");
  const [expires, setExpires] = useState("");
  const create = useAction<object, Notice>("post", () => "/notices");
  const update = useAction<object, Notice>("patch", () => `/notices/${notice?.id}`);
  const options = useMemo(() => (audiences.data ?? []).map((a, i) => ({
    value: i, label: `${a.label} · ${a.people} ${a.people === 1 ? "person" : "people"}`,
  })), [audiences.data]);
  const chosen = audience === "" ? null : audiences.data?.[Number(audience)];
  const unpublished = notice && (notice.state === "draft" || notice.state === "scheduled");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      if (notice) {
        await update.mutateAsync({ title, body, is_pinned: role === "admin" ? pinned : undefined,
          expires_at: toUtc(expires) ?? undefined, publish_now: mode === "now" && !!unpublished });
        toast.success("Notice updated.");
      } else {
        const n = await create.mutateAsync({ title, body, target_type: chosen!.target_type, target_id: chosen!.target_id,
          is_pinned: pinned, publish_now: mode === "now", published_at: mode === "schedule" ? toUtc(at) : null, expires_at: toUtc(expires) });
        toast.success(n.state === "live" ? `Posted to ${n.target_label}. Everyone there was notified.` : n.state === "scheduled" ? "Scheduled." : "Saved as a draft.");
      }
      onClose();
    } catch (err) { toast.error(errorMessage(err)); }
  }

  const busy = create.isPending || update.isPending;
  return (
    <Modal open onClose={onClose} size="lg" title={notice ? "Edit notice" : "New notice"}
           footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
             <Button type="submit" form="notice-form" disabled={busy || title.trim().length < 3 || body.trim().length < 3 || (!notice && !chosen) || (mode === "schedule" && !at)}>
               <Send size={16} /> {busy ? "Saving…" : notice ? (unpublished && mode === "now" ? "Save and publish" : "Save") : mode === "now" ? "Publish" : mode === "schedule" ? "Schedule" : "Save draft"}
             </Button></>}>
      <form id="notice-form" onSubmit={save} className="flex flex-col gap-4">
        {!notice && (
          <Field id="n-aud" label="Audience" required hint={role === "teacher" ? "You can post to your own course sections." : undefined}>
            <Select id="n-aud" value={audience} onChange={setAudience} placeholder={audiences.isLoading ? "Loading…" : "Choose who it's for"} options={options} />
          </Field>
        )}
        <Field id="n-title" label="Title" required>
          <input id="n-title" className={inputClass} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field id="n-body" label="Message" required>
          <textarea id="n-body" rows={6} maxLength={5000} className={`${inputClass} h-auto py-2`} value={body} onChange={(e) => setBody(e.target.value)} />
        </Field>
        {(!notice || unpublished) && (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-semibold">When</legend>
            <div className="flex flex-wrap gap-2">
              {([["now", "Publish now"], ...(!notice ? [["schedule", "Schedule"], ["draft", "Save as draft"]] : [["draft", "Keep unpublished"]])] as [typeof mode, string][]).map(([k, label]) => (
                <label key={k} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm ${mode === k ? "border-brand-sky bg-soft-sky/40" : "border-line"}`}>
                  <input type="radio" name="n-mode" checked={mode === k} onChange={() => setMode(k)} /> {label}
                </label>
              ))}
            </div>
            {mode === "schedule" && (
              <input type="datetime-local" aria-label="Publish at" className={`${inputClass} w-64`} value={at} onChange={(e) => setAt(e.target.value)} />
            )}
          </fieldset>
        )}
        <div className="flex flex-wrap items-end gap-4">
          <Field id="n-exp" label="Hide after (optional)">
            <input id="n-exp" type="datetime-local" className={`${inputClass} w-64`} value={expires} onChange={(e) => setExpires(e.target.value)} />
          </Field>
          {role === "admin" && (
            <label className="flex items-center gap-2 pb-2 text-sm font-semibold">
              <input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} /> <Pin size={14} /> Pin to the top
            </label>
          )}
        </div>
        {mode === "schedule" && <p className="flex items-center gap-1.5 text-xs text-muted"><CalendarClock size={13} /> The audience is notified when it goes live.</p>}
      </form>
    </Modal>
  );
}

/* -------------------------------------------------------------- Materials --- */

function Materials({ role }: { role: Role }) {
  const list = useMaterials();
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState<MaterialItem | null>(null);
  const remove = useAction<number>("delete", (id) => `/materials/${id}`);
  const groups = useMemo(() => {
    const m = new Map<string, MaterialItem[]>();
    for (const x of list.data ?? []) {
      const k = `${x.course_code} · ${x.course_title}${role === "teacher" ? ` · ${x.section}` : ""}`;
      m.set(k, [...(m.get(k) ?? []), x]);
    }
    return [...m.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [list.data, role]);

  return (
    <div className="flex flex-col gap-5">
      {role === "teacher" && (
        <div className="flex"><Button onClick={() => setAdding(true)}><Upload size={16} /> Share material</Button></div>
      )}
      {list.error ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : !list.data ? <Skeleton className="h-40" /> :
        groups.length === 0 ? (
          <EmptyState icon={<Paperclip size={28} />} title="No materials yet">
            {role === "teacher" ? "Share lecture notes, slides or links with a course section." : "Notes and slides your teachers share appear here."}
          </EmptyState>
        ) : groups.map(([course, items]) => (
          <Panel key={course} title={course} meta={`${items.length}`}>
            <ul className="flex flex-col divide-y divide-line">
              {items.map((m) => (
                <li key={m.id} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
                  <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-soft-sky">
                    {m.link ? <Link2 size={17} /> : <FileText size={17} />}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold">{m.title}</div>
                    {m.description && <div className="text-sm text-muted">{m.description}</div>}
                    <div className="flex flex-wrap gap-x-2 font-mono text-xs text-muted">
                      {m.file_name && <span>{m.file_name} · {fileSize(m.file_size)}</span>}
                      {m.uploaded_by && <span>{m.uploaded_by}</span>}
                      <span>{shortDate(m.created_at)}</span>
                    </div>
                  </div>
                  {m.link ? (
                    <a href={m.link} target="_blank" rel="noopener noreferrer" className="rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink" aria-label={`Open ${m.title}`}>
                      <ExternalLink size={16} />
                    </a>
                  ) : (
                    <button className="rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink" aria-label={`Download ${m.title}`}
                            onClick={() => downloadFile(`/materials/${m.id}/download`, m.file_name ?? "material").catch((e) => toast.error(errorMessage(e)))}>
                      <Download size={16} />
                    </button>
                  )}
                  {m.can_delete && (
                    <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger" aria-label={`Delete ${m.title}`} onClick={() => setDeleting(m)}>
                      <Trash2 size={16} />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </Panel>
        ))}
      {adding && <MaterialDialog onClose={() => setAdding(false)} />}
      <ConfirmDialog open={!!deleting} title="Delete this material?" tone="danger" confirmLabel="Delete" busy={remove.isPending}
                     message={deleting ? `Students won't see “${deleting.title}” any more.` : ""} onCancel={() => setDeleting(null)}
                     onConfirm={() => deleting && remove.mutate(deleting.id, { onSuccess: () => { setDeleting(null); toast.success("Deleted."); }, onError: (e) => toast.error(errorMessage(e)) })} />
    </div>
  );
}

function MaterialDialog({ onClose }: { onClose: () => void }) {
  const audiences = useAudiences();
  const qc = useQueryClient();
  const sections = (audiences.data ?? []).filter((a) => a.target_type === "offering");
  const [offering, setOffering] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [link, setLink] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const form = new FormData();
    form.set("offering_id", offering);
    form.set("title", title);
    if (description) form.set("description", description);
    if (link) form.set("link", link);
    if (file) form.set("file", file);
    setBusy(true);
    try {
      await api.post("/materials", form, { timeout: 120_000 });
      await qc.invalidateQueries({ queryKey: ["materials"] });
      toast.success("Shared. Students in that section were notified.");
      onClose();
    } catch (err) { toast.error(errorMessage(err)); } finally { setBusy(false); }
  }

  return (
    <Modal open onClose={onClose} title="Share material" description="A file (PDF, Office, images, code or ZIP, up to 20 MB) or a link."
           footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
             <Button type="submit" form="mat-form" disabled={busy || !offering || title.trim().length < 3 || (!file && !link)}>
               <Upload size={16} /> {busy ? "Uploading…" : "Share"}
             </Button></>}>
      <form id="mat-form" onSubmit={submit} className="flex flex-col gap-4">
        <Field id="m-off" label="Course section" required>
          <Select id="m-off" value={offering} onChange={setOffering} placeholder="Choose…"
                  options={sections.map((s) => ({ value: s.target_id!, label: `${s.label} · ${s.people} students` }))} />
        </Field>
        <Field id="m-title" label="Title" required>
          <input id="m-title" className={inputClass} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Lecture 7 slides: Deadlock" />
        </Field>
        <Field id="m-desc" label="Note (optional)">
          <input id="m-desc" className={inputClass} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field id="m-file" label="File">
          <input id="m-file" type="file" className="text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-sunken file:px-3 file:py-2 file:font-semibold"
                 accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.md,.zip,.png,.jpg,.jpeg,.c,.cpp,.py,.java,.sql"
                 onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
        <Field id="m-link" label="Or a link">
          <input id="m-link" type="url" className={inputClass} placeholder="https://" value={link} onChange={(e) => setLink(e.target.value)} />
        </Field>
      </form>
    </Modal>
  );
}
