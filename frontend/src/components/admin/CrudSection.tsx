import { Pencil, Plus, Trash2, Upload } from "lucide-react";
import { useState, type ReactNode } from "react";
import { errorMessage } from "@/api/client";
import { useAdminDelete, useAdminList, useAdminSave, type ImportKind } from "@/api/admin";
import { EmptyState, ErrorState } from "@/components/ui";
import { SearchInput } from "@/components/ui/form";
import { Button, ConfirmDialog, toast } from "@/components/ui/overlay";
import { DataTable, Pagination, type Column } from "@/components/ui/table";
import { EntityFormDialog, type FieldDef, type Values } from "./EntityForm";
import { ImportDialog } from "./ImportDialog";

export interface CrudConfig<T> {
  resource: string; // /admin/<resource>
  noun: string; // "course"
  columns: Column<T>[];
  fields: FieldDef[];
  defaults: Values;
  toForm: (row: T) => Values;
  label: (row: T) => string; // used in messages, e.g. "CSE-301"
  searchPlaceholder?: string;
  importKind?: ImportKind;
  canDelete?: boolean;
  formDescription?: string;
  rowActions?: (row: T) => ReactNode;
  pageSize?: number;
}

/**
 * Search + filters + paginated table + create/edit dialog + delete confirmation
 * (+ optional bulk import) for one admin resource.
 */
export function CrudSection<T extends { id: number }>({ config, filters, params = {}, emptyIcon }: {
  config: CrudConfig<T>;
  filters?: ReactNode;
  params?: Record<string, string | number | boolean | undefined>;
  emptyIcon: ReactNode;
}) {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<T | null>(null);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<T | null>(null);
  const [importing, setImporting] = useState(false);
  const pageSize = config.pageSize ?? 25;

  const filterKey = JSON.stringify(params);
  const [lastKey, setLastKey] = useState(filterKey);
  if (filterKey !== lastKey) { // filters changed: back to page 1
    setLastKey(filterKey);
    setPage(1);
  }

  const list = useAdminList<T>(config.resource, { ...params, q, page, page_size: pageSize });
  const save = useAdminSave<T>(config.resource);
  const remove = useAdminDelete(config.resource);
  const noun = config.noun;
  const Noun = noun[0].toUpperCase() + noun.slice(1);

  const columns: Column<T>[] = [
    ...config.columns,
    {
      key: "_actions", header: <span className="sr-only">Actions</span>, className: "w-px whitespace-nowrap text-right",
      render: (row) => (
        <div className="flex justify-end gap-1">
          {config.rowActions?.(row)}
          <button className="rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink" onClick={() => setEditing(row)}
                  aria-label={`Edit ${config.label(row)}`} title="Edit">
            <Pencil size={16} />
          </button>
          {config.canDelete !== false && (
            <button className="rounded-lg p-1.5 text-muted hover:bg-danger/10 hover:text-danger" onClick={() => setDeleting(row)}
                    aria-label={`Delete ${config.label(row)}`} title="Delete">
              <Trash2 size={16} />
            </button>
          )}
        </div>
      ),
    },
  ];

  if (list.error) return <ErrorState error={list.error} onRetry={() => list.refetch()} />;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder={config.searchPlaceholder ?? `Search ${noun}s`} />
        {filters}
        <div className="ml-auto flex gap-2">
          {config.importKind && (
            <Button variant="secondary" onClick={() => setImporting(true)}><Upload size={16} /> Import</Button>
          )}
          <Button onClick={() => setCreating(true)}><Plus size={17} /> Add {noun}</Button>
        </div>
      </div>

      <div className="card flex flex-col gap-3 px-5 pb-4 pt-4">
        <DataTable
          columns={columns}
          rows={list.data?.items}
          rowKey={(r) => r.id}
          loading={list.isLoading}
          empty={
            <EmptyState icon={emptyIcon} title={q ? `No ${noun}s match "${q}"` : `No ${noun}s yet`}>
              {q ? "Try a different search or clear the filters." : `Add the first ${noun} with the button above.`}
            </EmptyState>
          }
        />
        {list.data && <Pagination page={page} pageSize={pageSize} total={list.data.total} onPage={setPage} />}
      </div>

      <EntityFormDialog
        open={creating || editing !== null}
        editing={editing !== null}
        title={editing ? `Edit ${config.label(editing)}` : `Add ${noun}`}
        description={config.formDescription}
        fields={config.fields}
        initial={editing ? config.toForm(editing) : config.defaults}
        submitLabel={editing ? "Save changes" : `Add ${noun}`}
        onClose={() => { setCreating(false); setEditing(null); }}
        onSubmit={async (body) => {
          const saved = await save.mutateAsync({ id: editing?.id, body });
          toast.success(`${Noun} ${config.label(saved as T)} ${editing ? "updated" : "added"}.`);
          setCreating(false);
          setEditing(null);
        }}
      />

      <ConfirmDialog
        open={deleting !== null}
        title={`Delete ${deleting ? config.label(deleting) : noun}?`}
        message={`This removes the ${noun} permanently. If anything still uses it, it won't be deleted and you'll see what's using it.`}
        confirmLabel="Delete"
        tone="danger"
        busy={remove.isPending}
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await remove.mutateAsync(deleting.id);
            toast.success(`${Noun} ${config.label(deleting)} deleted.`);
          } catch (err) {
            toast.error(errorMessage(err));
          }
          setDeleting(null);
        }}
      />

      {config.importKind && (
        <ImportDialog kind={config.importKind} open={importing} onClose={() => setImporting(false)} />
      )}
    </div>
  );
}
