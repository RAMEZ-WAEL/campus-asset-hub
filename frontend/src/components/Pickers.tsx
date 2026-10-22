import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { assets, users } from "../api/endpoints";
import { useDebounced } from "../lib/hooks";
import { Field, Input, Select } from "./ui/Form";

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
  const options = query.data?.results ?? [];
  return (
    <div className="flex flex-col gap-2">
      <Field label={`Search ${label.toLowerCase()}`}>
        <Input type="search" placeholder="Tag, name or serial…" value={search} onChange={(e) => setSearch(e.target.value)} />
      </Field>
      <Field label={label} required={required} error={error}>
        <Select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
          <option value="">{query.isLoading ? "Loading…" : options.length ? "Choose an asset" : "No matching assets"}</option>
          {options.map((a) => (
            <option key={a.id} value={a.id}>
              {a.inventory_tag} — {a.name} ({a.department_detail.code.toUpperCase()})
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}

export function UserPicker({ label, value, onChange, error, required, department }: PickerProps & { department?: number }) {
  const [search, setSearch] = useState("");
  const q = useDebounced(search);
  const query = useQuery({
    queryKey: ["user-picker", q, department],
    queryFn: () => users.directory({ search: q, page_size: 50, memberships__department: department }),
  });
  const options = query.data?.results ?? [];
  return (
    <div className="flex flex-col gap-2">
      <Field label={`Search ${label.toLowerCase()}`}>
        <Input type="search" placeholder="Name, username or email…" value={search} onChange={(e) => setSearch(e.target.value)} />
      </Field>
      <Field label={label} required={required} error={error}>
        <Select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
          <option value="">{query.isLoading ? "Loading…" : options.length ? "Choose a person" : "No matching people"}</option>
          {options.map((u) => (
            <option key={u.id} value={u.id}>
              {u.display_name} ({u.username})
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}
