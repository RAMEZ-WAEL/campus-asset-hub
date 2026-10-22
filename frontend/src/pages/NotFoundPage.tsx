import { ButtonLink } from "../components/ui/Button";
import { EmptyState } from "../components/ui/Feedback";

export function NotFoundPage() {
  return (
    <EmptyState title="Page not found" action={<ButtonLink to="/">Back to dashboard</ButtonLink>}>
      The page you were looking for doesn't exist or you don't have access to it.
    </EmptyState>
  );
}
