import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError, downloadUrl } from "../api/client";
import { imports } from "../api/endpoints";
import type { ImportJob } from "../api/types";
import { useDepartments, useSession } from "../auth/session";
import { Badge } from "../components/ui/Badge";
import { Button, buttonClass } from "../components/ui/Button";
import { EmptyState, ErrorState, Spinner, errorMessage } from "../components/ui/Feedback";
import { Field, FormError, Select } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { DataTable, type Column } from "../components/ui/Table";
import { useToast } from "../components/ui/Toast";
import { formatDateTime } from "../lib/format";

const STATUS_TONE = { queued: "slate", processing: "blue", succeeded: "green", failed: "red" } as const;

function ImportResult({ job }: { job: ImportJob }) {
  if (job.status === "succeeded")
    return (
      <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
        Imported {job.created_count} of {job.total_rows} rows into {job.department_name}.
      </div>
    );
  if (job.status === "queued" || job.status === "processing")
    return (
      <div role="status" className="rounded-lg border border-sky-200 bg-sky-50 p-4 text-sm text-sky-900">
        {job.total_rows} rows queued for background processing. This page refreshes automatically.
      </div>
    );
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900">
      <p className="font-medium">Nothing was imported. Fix these problems and upload the file again.</p>
      <div className="mt-3 max-h-72 overflow-auto rounded border border-red-200 bg-surface">
        <table className="w-full text-left text-xs">
          <thead className="sticky top-0 bg-red-50">
            <tr>
              <th scope="col" className="px-3 py-2">Row</th>
              <th scope="col" className="px-3 py-2">Column</th>
              <th scope="col" className="px-3 py-2">Problem</th>
            </tr>
          </thead>
          <tbody>
            {job.errors.map((e, i) => (
              <tr key={i} className="border-t border-red-100">
                <td className="px-3 py-1.5 tabular">{e.row ?? "—"}</td>
                <td className="px-3 py-1.5 font-mono">{e.column ?? "—"}</td>
                <td className="px-3 py-1.5">{e.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function TransfersPage() {
  const { isStaffAnywhere, isManagerAnywhere } = useSession();
  const managed = useDepartments("manager");
  const [picked, setDepartment] = useState<number | "">("");
  const department = picked || (managed.length === 1 ? managed[0]!.id : "");
  const [lastJobId, setLastJobId] = useState<number | null>(null);
  const [noFile, setNoFile] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const client = useQueryClient();

  const history = useQuery({
    queryKey: ["imports"],
    queryFn: () => imports.list({ page_size: 10 }),
    enabled: isManagerAnywhere,
    refetchInterval: (q) => (q.state.data?.results.some((j) => j.status === "queued" || j.status === "processing") ? 2000 : false),
  });
  // Assets created in the background appear without a reload.
  const finished = history.data?.results.filter((j) => j.status === "succeeded").length ?? 0;
  const seen = useRef<number | null>(null);
  useEffect(() => {
    if (!history.isSuccess) return;
    if (seen.current !== null && finished > seen.current)
      ["assets", "dashboard"].forEach((k) => void client.invalidateQueries({ queryKey: [k] }));
    seen.current = finished;
  }, [finished, history.isSuccess, client]);
  const lastJob = history.data?.results.find((j) => j.id === lastJobId);

  const upload = useMutation({
    mutationFn: () => imports.upload(Number(department), fileRef.current!.files![0]!),
    onSuccess: (job) => {
      setLastJobId(job.id);
      client.invalidateQueries({ queryKey: ["imports"] });
      if (job.status === "succeeded") {
        ["assets", "dashboard"].forEach((k) => client.invalidateQueries({ queryKey: [k] }));
        toast(`Imported ${job.created_count} assets.`);
        if (fileRef.current) fileRef.current.value = "";
      }
    },
  });

  if (!isStaffAnywhere) return <ErrorState error={new ApiError(403, "This area is for department staff and managers.")} />;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const missing = !fileRef.current?.files?.length;
    setNoFile(missing);
    if (!missing) upload.mutate();
  };

  const columns: Column<ImportJob>[] = [
    { key: "file", header: "File", cell: (j) => <span className="font-mono text-xs">{j.filename}</span> },
    { key: "dept", header: "Department", cell: (j) => j.department_name },
    { key: "status", header: "Result", cell: (j) => <Badge tone={STATUS_TONE[j.status]}>{j.status === "succeeded" ? `${j.created_count} created` : j.status === "failed" ? `${j.errors.length} errors` : j.status}</Badge> },
    { key: "by", header: "By", cell: (j) => j.created_by.display_name, className: "hidden md:table-cell" },
    { key: "when", header: "When", cell: (j) => formatDateTime(j.created_at), className: "tabular" },
    { key: "view", header: <span className="sr-only">Details</span>, cell: (j) => (j.status === "failed" ? <Button size="sm" variant="ghost" onClick={() => setLastJobId(j.id)}>View errors</Button> : null) },
  ];

  return (
    <>
      <PageHeader title="Import & export" description="Bring inventory in from spreadsheets, or take it out for reporting." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Export inventory">
          <p className="text-sm text-muted">
            Download every asset you manage as CSV. Use the filters on the Inventory page to export a subset. Cells that look like spreadsheet formulas are neutralised.
          </p>
          <a className={`${buttonClass("secondary")} mt-4`} href={downloadUrl("/assets/export/")} download>
            Download all assets (CSV)
          </a>
        </Card>
        {isManagerAnywhere ? (
          <Card title="Import assets from CSV">
            <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
              <p className="text-sm text-muted">
                Imports are all-or-nothing: if any row has a problem, nothing is created and you get a list of errors by row. Up to 5,000 rows / 2 MB, UTF-8, with commas or semicolons.{" "}
                <a href={downloadUrl("/imports/template/")} className="font-medium text-brand-700 underline" download>
                  Download the template
                </a>
                .
              </p>
              <FormError message={upload.error ? errorMessage(upload.error) : null} />
              <Field label="Department" required>
                <Select value={department} onChange={(e) => setDepartment(e.target.value ? Number(e.target.value) : "")}>
                  <option value="">Choose…</option>
                  {managed.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="CSV file" required error={noFile ? "Choose a CSV file first." : undefined}>
                <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={() => setNoFile(false)} className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-brand-50 file:px-3 file:py-2 file:text-sm file:font-medium file:text-brand-700" />
              </Field>
              <div>
                <Button type="submit" loading={upload.isPending} disabled={!department}>
                  Validate and import
                </Button>
              </div>
            </form>
          </Card>
        ) : (
          <Card title="Import assets">
            <p className="text-sm text-muted">Imports are available to department managers.</p>
          </Card>
        )}
      </div>
      {lastJob && (
        <div className="mt-6">
          <ImportResult job={lastJob} />
        </div>
      )}
      {isManagerAnywhere && (
        <Card title="Recent imports" className="mt-6" padded={false}>
          {history.isLoading ? <Spinner /> : history.isError ? <ErrorState error={history.error} /> : history.data!.results.length ? <DataTable caption="Import history" columns={columns} rows={history.data!.results} /> : <EmptyState title="No imports yet" />}
        </Card>
      )}
    </>
  );
}
