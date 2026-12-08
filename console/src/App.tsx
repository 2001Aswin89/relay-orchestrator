import { Fragment, useCallback, useEffect, useState, type ReactNode } from "react";
import {
  api,
  ApiError,
  clearToken,
  getToken,
  RUN_STATUSES,
  setToken,
  type ApprovalView,
  type Health,
  type RunDetail,
  type RunSummary,
  type StepView,
  type WorkflowSummary,
} from "./api";

const BASE = "/console";
const TERMINAL = ["succeeded", "failed", "cancelled"];

// ------------------------------------------------------------------ routing

function usePath(): [string, (to: string) => void] {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const navigate = useCallback((to: string) => {
    window.history.pushState(null, "", BASE + to);
    setPath(BASE + to);
  }, []);
  return [path, navigate];
}

function Link({ to, nav, children }: { to: string; nav: (to: string) => void; children: ReactNode }) {
  return (
    <a
      href={BASE + to}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey) return;
        e.preventDefault();
        nav(to);
      }}
    >
      {children}
    </a>
  );
}

// ------------------------------------------------------------------ helpers

function usePoll<T>(load: () => Promise<T>, deps: unknown[], intervalMs = 2000) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    const run = () =>
      load()
        .then((d) => alive && (setData(d), setError(null)))
        .catch((e) => alive && setError(e.message));
    run();
    const id = setInterval(run, intervalMs);
    return () => {
      alive = false;
      clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, refresh: () => setTick((t) => t + 1) };
}

const fmtTime = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");

function ago(iso: string | null): string {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  return s < 60 ? `${s}s ago` : `${Math.round(s / 60)}m ago`;
}

function Status({ value }: { value: string }) {
  return <span className={`badge badge-${value}`}>{value}</span>;
}

function Json({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <span className="muted">—</span>;
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
}

function ErrorLine({ text }: { text: string | null }) {
  return text ? <p className="error">{text}</p> : null;
}

// ------------------------------------------------------------------ login

function Login({ onDone }: { onDone: () => void }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setToken(value.trim());
    try {
      await api("GET", "/workflows");
      onDone();
    } catch (err) {
      clearToken();
      setError(err instanceof ApiError && err.status === 401 ? "Invalid token" : String(err));
    }
  };
  return (
    <form className="login" onSubmit={submit}>
      <h1>Relay console</h1>
      <label>
        API token
        <input
          type="password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          autoFocus
          placeholder="RELAY_API_TOKEN"
        />
      </label>
      <button type="submit" disabled={!value.trim()}>
        Sign in
      </button>
      <ErrorLine text={error} />
    </form>
  );
}

// ------------------------------------------------------------------ pages

function RunsPage({ nav }: { nav: (to: string) => void }) {
  const params = new URLSearchParams(window.location.search);
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [workflow, setWorkflow] = useState(params.get("workflow_id") ?? "");
  const { data, error } = usePoll(
    () => {
      const q = new URLSearchParams();
      if (status) q.set("status", status);
      if (workflow) q.set("workflow_id", workflow);
      q.set("limit", "100");
      return api<{ runs: RunSummary[] }>("GET", `/runs?${q}`);
    },
    [status, workflow],
  );
  return (
    <section>
      <h2>Runs</h2>
      <div className="filters">
        <label>
          Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">all</option>
            {RUN_STATUSES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          Workflow{" "}
          <input value={workflow} onChange={(e) => setWorkflow(e.target.value)} placeholder="wf_…" />
        </label>
        <span className="muted">refreshes every 2 s</span>
      </div>
      <ErrorLine text={error} />
      <table>
        <thead>
          <tr>
            <th>Run</th>
            <th>Workflow</th>
            <th>Status</th>
            <th>Trigger</th>
            <th>Steps</th>
            <th>Tokens</th>
            <th>Created</th>
            <th>Error</th>
          </tr>
        </thead>
        <tbody>
          {data?.runs.map((r) => (
            <tr key={r.id}>
              <td>
                <Link to={`/runs/${r.id}`} nav={nav}>
                  <code>{r.id}</code>
                </Link>
              </td>
              <td>
                {r.workflow_id} <span className="muted">v{r.workflow_version}</span>
              </td>
              <td>
                <Status value={r.status} />
              </td>
              <td>{r.trigger_type}</td>
              <td>{r.steps_executed}</td>
              <td>{r.ai_tokens_used || ""}</td>
              <td>{fmtTime(r.created_at)}</td>
              <td className="muted">{r.error?.code ?? ""}</td>
            </tr>
          ))}
          {data && data.runs.length === 0 && (
            <tr>
              <td colSpan={8} className="muted">
                No runs.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

function StepRow({ step }: { step: StepView }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr className="clickable" onClick={() => setOpen(!open)}>
        <td>{open ? "▾" : "▸"} {step.sequence}</td>
        <td>{step.node_id}</td>
        <td>{step.type}</td>
        <td>
          <Status value={step.status} />
        </td>
        <td>{step.attempt}</td>
        <td>{step.duration_ms ?? ""}</td>
        <td>{step.tokens ? `${step.tokens.prompt} + ${step.tokens.completion}` : ""}</td>
        <td>
          <code className="small">{step.idempotency_key ?? ""}</code>
        </td>
        <td className="muted">{step.error?.code ?? ""}</td>
      </tr>
      {open && (
        <tr className="detail">
          <td colSpan={9}>
            <div className="grid">
              <div>
                <h4>Input</h4>
                <Json value={step.input} />
              </div>
              <div>
                <h4>Output</h4>
                <Json value={step.output} />
              </div>
              {step.error && (
                <div>
                  <h4>Error</h4>
                  <Json value={step.error} />
                </div>
              )}
              {step.ai_attempts != null && (
                <div>
                  <h4>AI calls</h4>
                  <Json value={step.ai_attempts} />
                </div>
              )}
            </div>
            <p className="muted">
              started {fmtTime(step.started_at)}
              {step.resume_at && ` · resumes ${fmtTime(step.resume_at)}`}
              {step.approval_id && ` · approval ${step.approval_id}`}
            </p>
          </td>
        </tr>
      )}
    </>
  );
}

function RunDetailPage({ id, nav }: { id: string; nav: (to: string) => void }) {
  const { data: run, error, refresh } = usePoll(() => api<RunDetail>("GET", `/runs/${id}`), [id]);
  const [actionError, setActionError] = useState<string | null>(null);
  const cancel = async () => {
    if (!confirm(`Cancel run ${id}?`)) return;
    try {
      await api("POST", `/runs/${id}/cancel`);
      setActionError(null);
      refresh();
    } catch (e) {
      setActionError((e as Error).message);
    }
  };
  if (!run) return <ErrorLine text={error} />;
  return (
    <section>
      <p>
        <Link to="/runs" nav={nav}>
          ← Runs
        </Link>
      </p>
      <h2>
        <code>{run.id}</code> <Status value={run.status} />
      </h2>
      <dl className="facts">
        <dt>Workflow</dt>
        <dd>
          {run.workflow_id} v{run.workflow_version}
        </dd>
        <dt>Trigger</dt>
        <dd>{run.trigger_type}</dd>
        <dt>Steps executed</dt>
        <dd>{run.steps_executed}</dd>
        <dt>AI tokens</dt>
        <dd>{run.ai_tokens_used}</dd>
        <dt>Created</dt>
        <dd>{fmtTime(run.created_at)}</dd>
        <dt>Finished</dt>
        <dd>{fmtTime(run.finished_at)}</dd>
        {run.cancel_requested && !TERMINAL.includes(run.status) && (
          <>
            <dt>Cancel</dt>
            <dd>requested</dd>
          </>
        )}
      </dl>
      {run.error && (
        <p className="error">
          <b>{run.error.code}</b> {run.error.message} {run.error.node_id && `(node ${run.error.node_id})`}
        </p>
      )}
      {!TERMINAL.includes(run.status) && (
        <button className="danger" onClick={cancel}>
          Cancel run
        </button>
      )}
      {run.status === "waiting_approval" && (
        <span className="muted">
          {" "}
          Waiting for a decision: see{" "}
          <Link to="/approvals" nav={nav}>
            Approvals
          </Link>
        </span>
      )}
      <ErrorLine text={actionError ?? error} />
      <h3>Trace</h3>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Node</th>
            <th>Type</th>
            <th>Status</th>
            <th>Attempts</th>
            <th>ms</th>
            <th>Tokens</th>
            <th>Idempotency key</th>
            <th>Error</th>
          </tr>
        </thead>
        <tbody>
          {run.steps.map((s) => (
            <StepRow key={s.sequence} step={s} />
          ))}
        </tbody>
      </table>
      <details>
        <summary>Trigger input</summary>
        <Json value={run.input} />
      </details>
      <details>
        <summary>Definition snapshot</summary>
        <Json value={run.definition_snapshot} />
      </details>
    </section>
  );
}

function ApprovalsPage({ nav }: { nav: (to: string) => void }) {
  const [all, setAll] = useState(false);
  const { data, error, refresh } = usePoll(
    () => api<{ approvals: ApprovalView[] }>("GET", all ? "/approvals" : "/approvals?status=pending"),
    [all],
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const decide = async (id: string, decision: "approve" | "reject") => {
    try {
      await api("POST", `/approvals/${id}/${decision}`);
      setActionError(null);
      refresh();
    } catch (e) {
      setActionError((e as Error).message);
    }
  };
  return (
    <section>
      <h2>Approvals</h2>
      <label className="filters">
        <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> show decided
      </label>
      <ErrorLine text={actionError ?? error} />
      <table>
        <thead>
          <tr>
            <th>Approval</th>
            <th>Run</th>
            <th>Workflow / node</th>
            <th>Message</th>
            <th>Status</th>
            <th>Decision</th>
          </tr>
        </thead>
        <tbody>
          {data?.approvals.map((a) => (
            <tr key={a.id}>
              <td>
                <code>{a.id}</code>
                <div className="muted">{fmtTime(a.created_at)}</div>
              </td>
              <td>
                <Link to={`/runs/${a.run_id}`} nav={nav}>
                  <code>{a.run_id}</code>
                </Link>
              </td>
              <td>
                {a.workflow_id} / {a.node_id}
              </td>
              <td className="message">{a.message}</td>
              <td>
                <Status value={a.status} />
              </td>
              <td>
                {a.status === "pending" ? (
                  <>
                    <button onClick={() => decide(a.id, "approve")}>Approve</button>{" "}
                    <button className="danger" onClick={() => decide(a.id, "reject")}>
                      Reject
                    </button>
                  </>
                ) : (
                  <span className="muted">
                    {a.decided_by} {fmtTime(a.decided_at)}
                  </span>
                )}
              </td>
            </tr>
          ))}
          {data && data.approvals.length === 0 && (
            <tr>
              <td colSpan={6} className="muted">
                Nothing waiting.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

function TriggerForm({ wf, nav }: { wf: WorkflowSummary; nav: (to: string) => void }) {
  const [text, setText] = useState("{}");
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    let input: unknown;
    try {
      input = JSON.parse(text);
    } catch {
      setError("Input must be valid JSON");
      return;
    }
    try {
      const res = await api<{ run_id: string }>("POST", `/workflows/${wf.id}/trigger`, { input });
      nav(`/runs/${res.run_id}`);
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <form className="trigger" onSubmit={submit}>
      <textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} />
      <button type="submit">Trigger run</button>
      <ErrorLine text={error} />
    </form>
  );
}

function WorkflowsPage({ nav }: { nav: (to: string) => void }) {
  const { data, error } = usePoll(() => api<{ workflows: WorkflowSummary[] }>("GET", "/workflows"), [], 5000);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section>
      <h2>Workflows</h2>
      <ErrorLine text={error} />
      <table>
        <thead>
          <tr>
            <th>Workflow</th>
            <th>Status</th>
            <th>Version</th>
            <th>Trigger</th>
            <th>Runs</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {[...(data?.workflows ?? [])]
            .sort((a, b) => Number(b.status === "published") - Number(a.status === "published"))
            .map((w) => (
            <Fragment key={w.id}>
              <tr>
                <td>
                  <b>{w.name}</b>
                  <div className="muted">
                    <code>{w.id}</code> {w.description}
                  </div>
                </td>
                <td>
                  <Status value={w.status} />
                  {w.has_unpublished_changes && w.status === "published" && (
                    <div className="muted">unpublished edits</div>
                  )}
                </td>
                <td>{w.version}</td>
                <td>{w.trigger_type}</td>
                <td>
                  <Link to={`/runs?workflow_id=${w.id}`} nav={nav}>
                    view
                  </Link>
                </td>
                <td>
                  {w.status === "published" && (
                    <button onClick={() => setOpen(open === w.id ? null : w.id)}>
                      {open === w.id ? "Close" : "Trigger…"}
                    </button>
                  )}
                </td>
              </tr>
              {open === w.id && (
                <tr className="detail">
                  <td colSpan={6}>
                    <TriggerForm wf={w} nav={nav} />
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </section>
  );
}

// ------------------------------------------------------------------ shell

function Header({ nav, onLogout }: { nav: (to: string) => void; onLogout: () => void }) {
  const { data } = usePoll(() => api<Health>("GET", "/health"), []);
  const age = data?.worker_last_seen
    ? (Date.now() - new Date(data.worker_last_seen).getTime()) / 1000
    : Infinity;
  return (
    <header>
      <b>Relay</b>
      <nav>
        <Link to="/workflows" nav={nav}>
          Workflows
        </Link>
        <Link to="/runs" nav={nav}>
          Runs
        </Link>
        <Link to="/approvals" nav={nav}>
          Approvals
        </Link>
      </nav>
      <span className={age < 15 ? "ok" : "warn"} title={data?.worker_last_seen ?? ""}>
        ● worker {ago(data?.worker_last_seen ?? null)}
      </span>
      <button className="link" onClick={onLogout}>
        Sign out
      </button>
    </header>
  );
}

export function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [path, nav] = usePath();
  if (!authed) return <Login onDone={() => setAuthed(true)} />;
  const route = path.split("?")[0].replace(/^\/console/, "").replace(/\/$/, "") || "/runs";
  const runMatch = route.match(/^\/runs\/([^/]+)$/);
  let page: ReactNode;
  if (runMatch) page = <RunDetailPage id={runMatch[1]} nav={nav} />;
  else if (route.startsWith("/approvals")) page = <ApprovalsPage nav={nav} />;
  else if (route.startsWith("/workflows")) page = <WorkflowsPage nav={nav} />;
  else page = <RunsPage key={window.location.search} nav={nav} />;
  return (
    <>
      <Header
        nav={nav}
        onLogout={() => {
          clearToken();
          setAuthed(false);
        }}
      />
      <main>{page}</main>
    </>
  );
}
