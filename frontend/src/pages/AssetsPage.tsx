import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { downloadUrl } from "../api/client";
import { assets, categories, departments } from "../api/endpoints";
import type { Asset, AssetStatus } from "../api/types";
import { useSession } from "../auth/session";
import { AssetStatusBadge, AvailabilityBadge } from "../components/ui/Badge";
import { ButtonLink, buttonClass } from "../components/ui/Button";
import { EmptyState, ErrorState, Spinner } from "../components/ui/Feedback";
import { Field, Input, Select } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { DataTable, Pagination, type Column } from "../components/ui/Table";
import { ASSET_STATUS_LABEL, formatDate } from "../lib/format";
import { useDebounced, useUrlFilters } from "../lib/hooks";

const PAGE_SIZE = 20;
const FILTERS = ["search", "department", "category", "status", "available", "ordering"] as const;

export function AssetsPage() {
  const { isStaffAnywhere } = useSession();
  const { values, page, set, setPage } = useUrlFilters(FILTERS);
  const [search, setSearch] = useState(values.search);
  const debounced = useDebounced(search);
  useEffect(() => {
    if (debounced !== values.search) set("search", debounced);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);

  const params = {
    search: values.search,
    department: values.department,
    category: values.category,
    status: values.status,
    available: values.available,
    ordering: values.ordering || "inventory_tag",
    page,
    page_size: PAGE_SIZE,
  };
  const list = useQuery({ queryKey: ["assets", params], queryFn: () => assets.list(params), placeholderData: keepPreviousData });
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => departments.list() });
  const cats = useQuery({ queryKey: ["categories"], queryFn: categories.list });

  const columns: Column<Asset>[] = [
    {
      key: "tag",
      header: "Asset",
      cell: (a) => (
        <Link to={`/assets/${a.id}`} className="group block min-w-0">
          <span className="font-mono text-xs text-muted">{a.inventory_tag}</span>
          <span className="block font-medium text-ink group-hover:text-brand-700 group-hover:underline">{a.name}</span>
        </Link>
      ),
    },
    { key: "category", header: "Category", cell: (a) => a.category_name },
    { key: "dept", header: "Department", cell: (a) => a.department_detail.name, className: "hidden md:table-cell" },
    { key: "location", header: "Location", cell: (a) => [a.building, a.room].filter(Boolean).join(", ") || "—", className: "hidden lg:table-cell" },
    { key: "status", header: "Status", cell: (a) => <AssetStatusBadge status={a.status} /> },
    { key: "avail", header: "Availability", cell: (a) => <AvailabilityBadge available={a.is_available} onLoan={a.has_active_loan} /> },
    { key: "warranty", header: "Warranty", cell: (a) => formatDate(a.warranty_expires), className: "hidden xl:table-cell tabular" },
  ];

  const exportQuery = { search: values.search, department: values.department, category: values.category, status: values.status, available: values.available };

  return (
    <>
      <PageHeader
        title="Inventory"
        description="Search equipment across your departments."
        actions={
          isStaffAnywhere && (
            <>
              <a className={buttonClass("secondary")} href={downloadUrl("/assets/export/", exportQuery)} download>
                Export CSV
              </a>
              <ButtonLink to="/assets/new">Add asset</ButtonLink>
            </>
          )
        }
      />
      <Card padded={false}>
        <form role="search" className="grid gap-3 border-b border-line p-4 sm:grid-cols-2 lg:grid-cols-6" onSubmit={(e) => e.preventDefault()}>
          <Field label="Search" className="lg:col-span-2">
            <Input type="search" placeholder="Tag, name, serial, model, room…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </Field>
          <Field label="Department">
            <Select value={values.department} onChange={(e) => set("department", e.target.value)}>
              <option value="">All</option>
              {depts.data?.results.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Category">
            <Select value={values.category} onChange={(e) => set("category", e.target.value)}>
              <option value="">All</option>
              {cats.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status">
            <Select value={values.status} onChange={(e) => set("status", e.target.value)}>
              <option value="">Any</option>
              {(Object.keys(ASSET_STATUS_LABEL) as AssetStatus[]).map((s) => (
                <option key={s} value={s}>
                  {ASSET_STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Availability">
            <Select value={values.available} onChange={(e) => set("available", e.target.value)}>
              <option value="">Any</option>
              <option value="true">Available now</option>
              <option value="false">Unavailable</option>
            </Select>
          </Field>
        </form>
        <div className="flex items-center justify-between gap-3 px-4 py-2 text-sm text-muted">
          <span aria-live="polite">{list.data ? `${list.data.count} assets` : ""}</span>
          <label className="flex items-center gap-2">
            Sort
            <select className="rounded border border-line-strong bg-surface px-2 py-1 text-sm text-ink" value={values.ordering || "inventory_tag"} onChange={(e) => set("ordering", e.target.value)}>
              <option value="inventory_tag">Tag</option>
              <option value="name">Name A–Z</option>
              <option value="-updated_at">Recently updated</option>
              <option value="warranty_expires">Warranty ending soonest</option>
            </select>
          </label>
        </div>
        {list.isLoading ? (
          <Spinner label="Loading inventory" />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : list.data && list.data.results.length === 0 ? (
          <EmptyState title="No assets match these filters">Try clearing the search or choosing another department.</EmptyState>
        ) : (
          <div className={list.isFetching ? "opacity-70 transition-opacity" : ""}>
            <DataTable caption="Assets" columns={columns} rows={list.data?.results ?? []} />
            <Pagination page={page} pageSize={PAGE_SIZE} count={list.data?.count ?? 0} onPage={setPage} />
          </div>
        )}
      </Card>
    </>
  );
}
