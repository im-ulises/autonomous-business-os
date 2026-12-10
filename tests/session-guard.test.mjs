import test from "node:test";
import assert from "node:assert/strict";
import { createBoundTokenProvider, sameScope } from "../lib/session-guard.ts";

const scope = (subject = "a", epoch = 1, workspace = "w", project = "p") =>
  ({ subject, workspace, project, epoch });
const session = (id = "a") => ({ data: { session: { user: { id }, access_token: "token-" + id } }, error: null });

test("current identity can obtain its own token, including after token refresh", async () => {
  const provider = createBoundTokenProvider("a", 1, () => scope(), async () => session());
  assert.equal(await provider(), "token-a");
});

test("old account callback cannot borrow new account token", async () => {
  let called = false;
  const provider = createBoundTokenProvider("a", 1, () => scope("b", 2), async () => {
    called = true; return session("b");
  });
  await assert.rejects(provider(), /sesión cambió/);
  assert.equal(called, false);
});

test("account change during getSession rejects even if original token is returned", async () => {
  let current = scope();
  let resolve;
  const pending = new Promise(r => { resolve = r; });
  const provider = createBoundTokenProvider("a", 1, () => current, () => pending);
  const request = provider();
  current = scope("b", 2);
  resolve(session());
  await assert.rejects(request, /sesión venció o cambió/);
});

test("logout and login to same account invalidates old epoch", async () => {
  let current = scope();
  const provider = createBoundTokenProvider("a", 1, () => current, async () => session());
  current = scope("a", 3);
  await assert.rejects(provider(), /sesión cambió/);
});

test("mismatching session and missing token fail closed", async () => {
  for (const result of [session("b"), {data:{session:null},error:null}, {...session(),error:new Error("auth")}]) {
    const provider = createBoundTokenProvider("a", 1, () => scope(), async () => result);
    await assert.rejects(provider(), /sesión venció o cambió/);
  }
});

test("old UI completion cannot match changed project, workspace, identity or epoch", () => {
  const initial = scope();
  assert.equal(sameScope(initial, {...initial}), true);
  for (const next of [scope("b",2),scope("a",3),scope("a",1,"other"),scope("a",1,"w","other")]) {
    assert.equal(sameScope(initial,next),false);
  }
});
