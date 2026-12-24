import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { assets, users } from "../api/endpoints";
import type { UserSummary } from "../api/types";
import { useDebounced } from "../lib/hooks";
import { Field, Input, Select } from "./ui/Form";

interface Option {
  id: number;
  text: string;
}

/**
 * The options to show, always including the current choice. Without this, a new
 * search removes the chosen entry from the list while the form still submits it.
 */
function useOptions(found: Option[], value: number | null, initial?: Option | null) {
  const [known, setKnown] = useState<Option | null>(initial ?? null);
  const chosen = [known, initial].find((o) => o?.id === value);
  const options = chosen && !found.some((o) => o.id === chosen.id) ? [chosen, ...found] : found;
  const remember = (id: number | null) => setKnown(options.find((o) => o.id === id) ?? null);
  return { options, remember };
}

interface PickerProps {
  label: string;
  value: number | null;
  onChange: (id: number | null) => void;
  error?: string;
  required?: boolean;
}

/** Search box + result list. Keeps native controls for accessibility. */
export function AssetPicker({
  label,
  value,
  onChange,
  error,
  required,
  filters,
}: PickerProps & { filters?: Record<string, string | number | boolean> }) {
  const [search, setSearch] = useState("");
  const q = useDebounced(search);
  const query = useQuery({
    queryKey: ["asset-picker", q, filters],
    queryFn: () => assets.list({ search: q, page_size: 25, ordering: "inventory_tag", ...filters }),
  });
  const found = (query.data?.results ?? []).map((a) => ({
    id: a.id,
    text: `${a.inventory_tag} — ${a.name} (${a.department_detail.code.toUpperCase()})`,
  }));
  const { options, remember } = useOptions(found, value);
  return (
    <div className="flex flex-col gap-2">
      <Field label={`Search ${label.toLowerCase()}`}>
        <Input type="search" placeholder="Tag, name or serial…" value={search} onChange={(e) => setSearch(e.target.value)} />
      </Field>
      <Field label={label} required={required} error={error}>
        <Select
          value={value ?? ""}
          onChange={(e) => {
            const id = e.target.value ? Number(e.target.value) : null;
            remember(id);
            onChange(id);
          }}
        >
          <option value="">{query.isLoading ? "Loading…" : found.length ? "Choose an asset" : "No matching assets"}</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.text}
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}

export function UserPicker({
  label,
  value,
  onChange,
  error,
  required,
  department,
  current,
}: PickerProps & { department?: number; current?: UserSummary | null }) {
  const [search, setSearch] = useState("");
  const q = useDebounced(search);
  const query = useQuery({
    queryKey: ["user-picker", q, department],
    queryFn: () => users.directory({ search: q, page_size: 50, department }),
  });
  const describe = (u: UserSummary) => ({ id: u.id, text: `${u.display_name} (${u.username})` });
  const found = (query.data?.results ?? []).map(describe);
  const { options, remember } = useOptions(found, value, current && describe(current));
  return (
    <div className="flex flex-col gap-2">
      <Field label={`Search ${label.toLowerCase()}`}>
        <Input type="search" placeholder="Name, username or email…" value={search} onChange={(e) => setSearch(e.target.value)} />
      </Field>
      <Field label={label} required={required} error={error}>
        <Select
          value={value ?? ""}
          onChange={(e) => {
            const id = e.target.value ? Number(e.target.value) : null;
            remember(id);
            onChange(id);
          }}
        >
          <option value="">{query.isLoading ? "Loading…" : found.length ? "Choose a person" : "No matching people"}</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.text}
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}
