/** Scope guards shared by the authenticated UI and its regression tests. */
export type RequestScope = {
  subject: string;
  workspace: string;
  project: string;
  epoch: number;
};

export function sameScope(a: RequestScope, b: RequestScope): boolean {
  return a.subject === b.subject && a.workspace === b.workspace &&
    a.project === b.project && a.epoch === b.epoch;
}

type SessionResult = {
  data: { session: { user: { id: string }; access_token: string } | null };
  error: unknown;
};

export function createBoundTokenProvider(
  subject: string,
  epoch: number,
  currentScope: () => RequestScope,
  getSession: () => Promise<SessionResult>,
): () => Promise<string> {
  const current = () => {
    const scope = currentScope();
    return Boolean(subject && scope.subject === subject && scope.epoch === epoch);
  };
  return async () => {
    if (!current()) throw new Error("Tu sesión cambió. Vuelve a intentar.");
    const result = await getSession();
    const session = result.data.session;
    if (result.error || !session?.access_token || session.user.id !== subject || !current()) {
      throw new Error("Tu sesión venció o cambió. Vuelve a iniciar sesión.");
    }
    return session.access_token;
  };
}
