import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { downloadTemplate, runImport, type ImportKind, type ImportResult } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { Button, Modal, toast } from "@/components/ui/overlay";

const NOTES: Record<ImportKind, string> = {
  students: "Matched on student_no: existing students are updated, new ones created and enrolled in their section's courses. The default password is the student ID.",
  teachers: "Matched on employee_code. Department is the code (CSE, EEE). Separate aliases with ';'. The default password is the employee code.",
  courses: "Matched on code. course_type is theory or lab; labs need lab_slot_span 2 or 3. is_core is yes or no.",
  rooms: "Matched on code. room_type is classroom, lab or hall. exam_capacity is the number of spaced exam seats.",
};

/**
 * Two-step import: "Check file" runs a dry run that saves nothing and lists every
 * problem by row; "Import" saves all rows in one transaction.
 */
export function ImportDialog({ kind, open, onClose }: { kind: ImportKind; open: boolean; onClose: () => void }) {
  const inputId = useId();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState<"check" | "import" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) { setFile(null); setCheck(null); setError(null); setBusy(null); }
  }, [open]);

  async function doCheck(f: File) {
    setBusy("check"); setError(null); setCheck(null);
    try { setCheck(await runImport(kind, f, true)); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(null); }
  }

  async function doImport() {
    if (!file) return;
    setBusy("import"); setError(null);
    try {
      const r = await runImport(kind, file, false);
      if (r.committed) {
        toast.success(`Imported ${r.total_rows} ${kind}: ${r.created} added, ${r.updated} updated.`);
        void qc.invalidateQueries({ queryKey: ["admin"] });
        void qc.invalidateQueries({ queryKey: ["dashboard"] });
        onClose();
      } else {
        setCheck(r);
      }
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(null); }
  }

  const ok = check && check.errors.length === 0;
  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title={`Import ${kind}`}
      description="Upload a CSV (UTF-8) or Excel .xlsx file. Nothing is saved until you press Import."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={doImport} disabled={!ok || busy !== null}>
            {busy === "import" ? "Importing…" : ok ? `Import ${check.total_rows} rows` : "Import"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-5">
        <div className="flex flex-col gap-3 rounded-xl bg-sunken p-4 text-sm">
          <p className="text-muted">{NOTES[kind]}</p>
          <Button variant="secondary" size="sm" className="self-start"
                  onClick={() => downloadTemplate(kind).catch((e) => toast.error(errorMessage(e)))}>
            <Download size={15} /> Download template
          </Button>
        </div>

        <label htmlFor={inputId}
               className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed border-line px-6 py-8 text-center transition hover:border-brand-sky/60">
          <FileSpreadsheet size={28} className="text-muted" />
          <span className="font-semibold">{file ? file.name : "Choose a .csv or .xlsx file"}</span>
          <span className="text-xs text-muted">{file ? `${(file.size / 1024).toFixed(1)} KB · choose another to replace` : "Up to 5 MB, 5,000 rows"}</span>
          <input
            id={inputId} type="file" accept=".csv,.xlsx" className="sr-only"
            onChange={(e) => { const f = e.target.files?.[0] ?? null; setFile(f); if (f) void doCheck(f); e.target.value = ""; }}
          />
        </label>

        {busy === "check" && <p className="text-sm text-muted" role="status">Checking every row…</p>}
        {error && <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{error}</p>}

        {check && (
          <div className="flex flex-col gap-3" aria-live="polite">
            {ok ? (
              <p className="flex items-start gap-2 rounded-lg bg-soft-green px-3 py-2.5 text-sm">
                <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-brand-green" />
                <span>All {check.total_rows} rows are valid: <strong>{check.created}</strong> will be added and <strong>{check.updated}</strong> updated.</span>
              </p>
            ) : (
              <>
                <p className="flex items-start gap-2 rounded-lg bg-danger/10 px-3 py-2.5 text-sm">
                  <AlertTriangle size={18} className="mt-0.5 shrink-0 text-danger" />
                  <span>{check.errors.length} of {check.total_rows} rows need fixing. Nothing will be saved until every row is valid.</span>
                </p>
                <div className="max-h-64 overflow-y-auto rounded-lg border border-line">
                  <table className="w-full text-sm">
                    <thead className="sticky top-0 bg-surface">
                      <tr className="border-b border-line text-left">
                        <th className="eyebrow w-20 px-3 py-2">Row</th>
                        <th className="eyebrow px-3 py-2">Problem</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {check.errors.map((e) => (
                        <tr key={`${e.row}-${e.message}`}>
                          <td className="px-3 py-2 font-mono">{e.row}</td>
                          <td className="px-3 py-2">{e.message}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
