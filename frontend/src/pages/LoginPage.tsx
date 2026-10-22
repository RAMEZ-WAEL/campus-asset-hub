import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { useSession } from "../auth/session";
import { Button } from "../components/ui/Button";
import { errorMessage } from "../components/ui/Feedback";
import { Field, FormError, Input } from "../components/ui/Form";

export function LoginPage() {
  const { user, login, expired } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (user) return <Navigate to={from} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
      setPassword("");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden overflow-hidden bg-brand-900 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="size-10" />
          <span className="text-lg font-semibold">Campus Asset Hub</span>
        </div>
        <div className="max-w-md">
          <p className="text-3xl leading-tight font-semibold">Every laptop, projector and oscilloscope — accounted for.</p>
          <p className="mt-4 text-brand-100/80">
            Inventory, reservations, loans and maintenance for university departments, with a full audit trail.
          </p>
        </div>
        <svg className="absolute -right-24 -bottom-24 size-[28rem] text-white/5" viewBox="0 0 48 48" aria-hidden>
          <path d="M8 16l16-9 16 9v16l-16 9-16-9z" fill="none" stroke="currentColor" strokeWidth="1.2" />
          <path d="M8 16l16 9 16-9M24 25v16" fill="none" stroke="currentColor" strokeWidth="1.2" />
        </svg>
      </div>
      <div className="flex items-center justify-center px-6 py-12">
        <form onSubmit={onSubmit} className="w-full max-w-sm" noValidate>
          <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-1 text-sm text-muted">Use your Campus Asset Hub account.</p>
          <div className="mt-8 flex flex-col gap-4">
            {expired && <FormError message="Your session expired. Please sign in again." />}
            <FormError message={error} />
            <Field label="Username" required>
              <Input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
            </Field>
            <Field label="Password" required>
              <Input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            <Button type="submit" loading={pending} disabled={!username || !password} className="mt-2 w-full">
              Sign in
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
