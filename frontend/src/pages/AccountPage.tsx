import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { auth } from "../api/endpoints";
import { useSession } from "../auth/session";
import { Button } from "../components/ui/Button";
import { errorMessage, fieldError } from "../components/ui/Feedback";
import { Field, FormError, Input } from "../components/ui/Form";
import { Card, DescriptionList, PageHeader } from "../components/ui/Layout";
import { useToast } from "../components/ui/Toast";

export function AccountPage() {
  const { user } = useSession();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const mutation = useMutation({
    mutationFn: () => auth.changePassword(current, next),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      toast("Password changed.");
    },
  });
  if (!user) return null;
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };
  return (
    <>
      <PageHeader title="Your account" />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Profile">
          <DescriptionList
            items={[
              ["Name", user.display_name],
              ["Username", user.username],
              ["Email", user.email],
              ["Access", user.is_system_admin ? "System administrator" : "Department member"],
              [
                "Departments",
                user.memberships.map((m) => `${m.department_name} (${m.role})`).join(", ") || "None",
              ],
            ]}
          />
        </Card>
        <Card title="Change password">
          <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
            <FormError message={mutation.error && !fieldError(mutation.error, "new_password") && !fieldError(mutation.error, "current_password") ? errorMessage(mutation.error) : null} />
            <Field label="Current password" required error={fieldError(mutation.error, "current_password")}>
              <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
            </Field>
            <Field label="New password" required hint="At least 10 characters, not a common password." error={fieldError(mutation.error, "new_password")}>
              <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
            </Field>
            <div>
              <Button type="submit" loading={mutation.isPending} disabled={!current || !next}>
                Update password
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </>
  );
}
