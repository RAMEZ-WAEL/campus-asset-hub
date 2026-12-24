import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { ApiError, sessionEvents } from "../api/client";
import { auth, departments } from "../api/endpoints";
import type { Department, Me, Role } from "../api/types";

const RANK: Record<Role, number> = { borrower: 1, staff: 2, manager: 3 };

export interface Session {
  user: Me | null;
  loading: boolean;
  /** Set when the server could not tell who is signed in (not when nobody is). */
  error: unknown;
  retry: () => void;
  expired: boolean;
  login: (username: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
  /** Highest role the user holds in a department (admins count as manager). */
  roleIn: (departmentId: number | null | undefined) => Role | null;
  can: (departmentId: number | null | undefined, minRole: Role) => boolean;
  /** Departments where the user holds at least ``minRole``. */
  departmentsWith: (minRole: Role) => Me["memberships"];
  isAdmin: boolean;
  isStaffAnywhere: boolean;
  isManagerAnywhere: boolean;
}

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [expired, setExpired] = useState(false);
  const meQuery = useQuery({
    queryKey: ["me"],
    queryFn: auth.me,
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
    staleTime: 5 * 60_000,
  });
  const user = meQuery.data ?? null;

  useEffect(() => {
    const onExpired = () => {
      if (queryClient.getQueryData(["me"])) setExpired(true);
      queryClient.setQueryData(["me"], null);
    };
    sessionEvents.addEventListener("session-expired", onExpired);
    return () => sessionEvents.removeEventListener("session-expired", onExpired);
  }, [queryClient]);

  const login = useCallback(
    async (username: string, password: string) => {
      const me = await auth.login(username, password);
      // Drop data cached for any previous user, but keep the "me" query (and its
      // observer) alive so the new session is picked up immediately.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      queryClient.setQueryData(["me"], me);
      setExpired(false);
      return me;
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await auth.logout();
    } finally {
      queryClient.setQueryData(["me"], null);
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    }
  }, [queryClient]);

  const value = useMemo<Session>(() => {
    const isAdmin = Boolean(user?.is_system_admin);
    const roleIn = (departmentId: number | null | undefined): Role | null => {
      if (!user) return null;
      if (isAdmin) return "manager";
      return user.memberships.find((m) => m.department_id === departmentId)?.role ?? null;
    };
    const can = (departmentId: number | null | undefined, minRole: Role) => {
      const role = roleIn(departmentId);
      return role !== null && RANK[role] >= RANK[minRole];
    };
    const departmentsWith = (minRole: Role) =>
      (user?.memberships ?? []).filter((m) => isAdmin || RANK[m.role] >= RANK[minRole]);
    return {
      user,
      loading: meQuery.isLoading,
      error: meQuery.error instanceof ApiError && meQuery.error.status === 401 ? null : meQuery.error,
      retry: () => void meQuery.refetch(),
      expired,
      login,
      logout,
      roleIn,
      can,
      departmentsWith,
      isAdmin,
      isStaffAnywhere: isAdmin || departmentsWith("staff").length > 0,
      isManagerAnywhere: isAdmin || departmentsWith("manager").length > 0,
    };
  }, [user, meQuery, expired, login, logout]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

/**
 * Active departments where the user holds at least `minRole`. Read from the
 * server rather than from the memberships, because a system administrator can
 * act everywhere without belonging to any department.
 */
export function useDepartments(minRole: Role): Department[] {
  const { can } = useSession();
  const query = useQuery({ queryKey: ["departments"], queryFn: () => departments.list() });
  return (query.data?.results ?? []).filter((d) => d.is_active && can(d.id, minRole));
}

export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside <SessionProvider>");
  return ctx;
}
