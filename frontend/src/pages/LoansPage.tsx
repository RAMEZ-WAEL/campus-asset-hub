import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { loans } from "../api/endpoints";
import type { Loan } from "../api/types";
import { useSession } from "../auth/session";
import { ExtendLoanDialog, IssueLoanDialog, MarkLostDialog, ReturnLoanDialog } from "../components/Workflows";
import { LoanStatusBadge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState, ErrorState, Spinner } from "../components/ui/Feedback";
import { Field, Input, Select } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { DataTable, Pagination, type Column } from "../components/ui/Table";
import { formatDateTime, relativeTo } from "../lib/format";
import { usePageFallback, useSearchBox, useUrlFilters } from "../lib/hooks";

const PAGE_SIZE = 20;

export function LoansPage() {
  const { isStaffAnywhere, can } = useSession();
  const { values, page, set, update, setPage } = useUrlFilters(["state", "overdue", "mine", "search"] as const);
  const [params, setParams] = useSearchParams();
  const [issueOpen, setIssueOpen] = useState(params.get("new") === "1");
  const [returning, setReturning] = useState<Loan | null>(null);
  const [extending, setExtending] = useState<Loan | null>(null);
  const [losing, setLosing] = useState<Loan | null>(null);
  const [search, setSearch] = useSearchBox(values.search, (text) => set("search", text));

  const state = values.overdue === "true" ? "overdue" : values.state || "active";
  const query = {
    status: state === "overdue" ? "active" : state === "all" ? undefined : state,
    overdue: state === "overdue" ? true : undefined,
    mine: values.mine === "true" || !isStaffAnywhere ? true : undefined,
    search: values.search,
    ordering: state === "active" || state === "overdue" ? "due_at" : "-issued_at",
    page,
    page_size: PAGE_SIZE,
  };
  const list = useQuery({ queryKey: ["loans", query], queryFn: () => loans.list(query), placeholderData: keepPreviousData });

  const steppingBack = usePageFallback(list.error, page, setPage);

  const columns: Column<Loan>[] = [
    {
      key: "asset",
      header: "Asset",
      cell: (l) => (
        <Link to={`/assets/${l.asset}`} className="block hover:underline">
          <span className="font-mono text-xs text-muted">{l.asset_detail.inventory_tag}</span>
          <span className="block font-medium">{l.asset_detail.name}</span>
        </Link>
      ),
    },
    { key: "borrower", header: "Borrower", cell: (l) => l.borrower_detail.display_name },
    { key: "issued", header: "Issued", cell: (l) => formatDateTime(l.issued_at), className: "hidden lg:table-cell tabular" },
    {
      key: "due",
      header: "Due",
      cell: (l) => (
        <span className="tabular">
          {formatDateTime(l.due_at)}
          {l.status === "active" && <span className={`block text-xs ${l.is_overdue ? "font-medium text-red-700" : "text-muted"}`}>{relativeTo(l.due_at)}</span>}
        </span>
      ),
    },
    { key: "status", header: "Status", cell: (l) => <LoanStatusBadge status={l.status} overdue={l.is_overdue} /> },
    {
      key: "actions",
      header: <span className="sr-only">Actions</span>,
      className: "text-right",
      cell: (l) =>
        l.status === "active" && l.can_manage ? (
          <div className="flex flex-wrap gap-2 sm:justify-end">
            <Button size="sm" onClick={() => setReturning(l)}>
              Check in
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setExtending(l)}>
              Extend
            </Button>
            {can(l.asset_detail.department_id, "manager") && (
              <Button size="sm" variant="ghost" onClick={() => setLosing(l)}>
                Mark lost
              </Button>
            )}
          </div>
        ) : null,
    },
  ];

  const closeIssue = () => {
    setIssueOpen(false);
    if (params.get("new")) {
      params.delete("new");
      setParams(params, { replace: true });
    }
  };

  return (
    <>
      <PageHeader
        title="Loans"
        description={isStaffAnywhere ? "Check equipment out and back in." : "Equipment you have borrowed."}
        actions={isStaffAnywhere && <Button onClick={() => setIssueOpen(true)}>Issue a loan</Button>}
      />
      <Card padded={false}>
        <form role="search" className="flex flex-wrap items-end gap-3 border-b border-line p-4" onSubmit={(e) => e.preventDefault()}>
          <Field label="Show" className="w-44">
            <Select
              value={state}
              onChange={(e) => update({ overdue: "", state: e.target.value === "active" ? "" : e.target.value })}
            >
              <option value="active">Active</option>
              <option value="overdue">Overdue</option>
              <option value="returned">Returned</option>
              <option value="lost">Lost</option>
              <option value="all">All</option>
            </Select>
          </Field>
          {isStaffAnywhere && (
            <>
              <Field label="Search" className="w-64">
                <Input type="search" placeholder="Tag, asset or borrower" value={search} onChange={(e) => setSearch(e.target.value)} />
              </Field>
              <Field label="Borrower" className="w-44">
                <Select value={values.mine} onChange={(e) => set("mine", e.target.value)}>
                  <option value="">Everyone</option>
                  <option value="true">Only me</option>
                </Select>
              </Field>
            </>
          )}
        </form>
        {list.isLoading || steppingBack ? (
          <Spinner label="Loading loans" />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : list.data!.results.length === 0 ? (
          <EmptyState title={state === "overdue" ? "No overdue loans" : "No loans to show"} />
        ) : (
          <>
            <DataTable caption="Loans" columns={columns} rows={list.data!.results} />
            <Pagination page={page} pageSize={PAGE_SIZE} count={list.data!.count} onPage={setPage} />
          </>
        )}
      </Card>
      {issueOpen && <IssueLoanDialog open onClose={closeIssue} />}
      {returning && <ReturnLoanDialog loan={returning} onClose={() => setReturning(null)} />}
      {extending && <ExtendLoanDialog loan={extending} onClose={() => setExtending(null)} />}
      {losing && <MarkLostDialog loan={losing} onClose={() => setLosing(null)} />}
    </>
  );
}
