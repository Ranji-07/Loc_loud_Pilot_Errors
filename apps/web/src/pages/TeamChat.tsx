import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, ArrowUp, Code2, Crown, FlaskConical, Info, Layers, Loader2, Lock, Pencil, Plus, RefreshCw,
  Search, Settings2, Sparkles, type LucideIcon } from "lucide-react";
import { team, type PromptRefinement, type TeamMessage, type TeamRole, type TeamState } from "../api";

type Tab = "all" | TeamRole;
const ROLES: TeamRole[] = ["lead", "developer", "tester", "researcher"];
const LABEL: Record<Tab, string> = { all: "All", lead: "Lead", developer: "Developer", tester: "Tester", researcher: "Researcher" };
const ICON: Record<Tab, LucideIcon> = { all: Layers, lead: Crown, developer: Code2, tester: FlaskConical, researcher: Search };
const short = (model: string) => model.replace(/^[^/]+\//, "").replace(/-free$/, "");
const REPLY_STYLES = {
  standard: { label: "Standard", instruction: "" },
  brief: { label: "Brief summary", instruction: "Reply with a short summary and the key evidence, if any." },
  checklist: { label: "Checklist", instruction: "Reply as a checklist, distinguishing completed, pending, and unverified items where applicable." },
};
type ReplyStyle = keyof typeof REPLY_STYLES;
const REWRITE_LABELS = { grammar: "Grammar", clear: "Clear English", structured: "Structured task" };
const HANDOFFS = {
  lead: { next: "developer", draft: "Follow the Lead’s plan in this session. Check what already exists, implement only what is missing, and report the tests you ran and their results. If there is no actionable plan, stop and say so." },
  developer: { next: "tester", draft: "Verify the Lead’s acceptance criteria against the current project and the Developer’s report in this session. Report what passed, failed, or was not verified. Do not edit files." },
} as const;

function Msg({ m }: { m: TeamMessage }) {
  const Icon = ICON[m.role];
  return <div className="space-y-3" data-testid="message">
    <div className="ml-auto w-fit max-w-[85%] rounded-2xl bg-surface-2 px-4 py-2.5 text-sm">
      <p className="whitespace-pre-wrap break-words">{m.text}</p>
      {m.original && <details className="mt-1 text-xs text-muted"><summary className="cursor-pointer list-none" title="Cleaned up from your original">
        <Sparkles aria-label="Cleaned up. Show original" className="inline h-3 w-3" /></summary><p className="mt-1 whitespace-pre-wrap">{m.original}</p></details>}
    </div>
    <div className="max-w-[92%] text-sm">
      <div className="mb-1 flex items-center gap-1.5 text-xs text-muted">
        <Icon aria-hidden className="h-3.5 w-3.5" /><span>{LABEL[m.role]}</span><span aria-hidden>·</span><span title={m.model}>{short(m.model)}</span>
        {m.duration_ms !== null && <span>· {Math.round(m.duration_ms / 1000)}s</span>}
        {m.tools.length > 0 && <span title={`Used: ${m.tools.join(", ")}`}>· {m.tools.length} tool{m.tools.length > 1 ? "s" : ""}</span>}
      </div>
      {m.status === "running" ? <p className="flex items-center gap-2 text-muted"><Loader2 aria-hidden className="h-4 w-4 animate-spin" />Working</p> :
        m.status === "error" ? <p role="alert" className="flex items-start gap-2 text-danger"><AlertCircle aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />{m.error}</p> :
        <p className="whitespace-pre-wrap break-words leading-relaxed">{m.reply || "No reply text."}</p>}
      {m.hints.length > 0 && m.status !== "running" && <p className="mt-1.5 flex items-start gap-1.5 text-xs text-muted"><Info aria-hidden className="mt-0.5 h-3 w-3 shrink-0" />{m.hints.join(" ")}</p>}
    </div>
  </div>;
}

const quiet = "cursor-pointer rounded-full bg-transparent px-2 py-1 text-xs text-muted hover:bg-surface hover:text-text focus-visible:outline-2 focus-visible:outline-accent";

export default function TeamChat() {
  const [state, setState] = useState<TeamState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("all");
  const [role, setRole] = useState<TeamRole>("lead");
  const [text, setText] = useState("");
  const [original, setOriginal] = useState<string | null>(null);
  const [override, setOverride] = useState("");
  const [hints, setHints] = useState<string[]>([]);
  const [refined, setRefined] = useState<PromptRefinement | null>(null);
  const [replyStyle, setReplyStyle] = useState<ReplyStyle>("standard");
  const [review, setReview] = useState<string | null>(null);
  const [roles, setRoles] = useState(false);
  const [busy, setBusy] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const guard = useCallback(async (fn: () => Promise<TeamState | void>) => {
    setBusy(true);
    try { const next = await fn(); if (next) setState(next); setError(null); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }, []);
  const load = useCallback(async () => { try { setState(await team.state()); setError(null); } catch (e) { setError((e as Error).message); } }, []);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!state?.busy) return;
    const t = setInterval(() => void load(), 2000);
    return () => clearInterval(t);
  }, [state?.busy, load]);
  useEffect(() => { if (tab !== "all") setRole(tab); }, [tab]);
  useEffect(() => { bottom.current?.scrollIntoView?.({ block: "end" }); }, [state?.messages.length, state?.busy]);
  useEffect(() => {
    const el = box.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 220)}px`; }
  }, [text]);
  useEffect(() => {
    if (!text.trim()) { setHints([]); return; }
    const t = setTimeout(() => { team.hint(role, text, override || undefined).then(h => setHints(h.hints)).catch(() => setHints([])); }, 400);
    return () => clearTimeout(t);
  }, [text, role, override, state?.auto]);

  const messages = useMemo(() => (state?.messages ?? []).filter(m => tab === "all" || m.role === tab), [state?.messages, tab]);
  const counts = useMemo(() => Object.fromEntries(ROLES.map(r => [r, (state?.messages ?? []).filter(m => m.role === r).length])), [state?.messages]);
  const current = state?.roles.find(r => r.id === role);
  const ready = !!state && state.opencode_found && state.agents_ready;
  const model = override || current?.model;
  const instruction = REPLY_STYLES[replyStyle].instruction;
  const prompt = text.trim() + (instruction ? `\n\nResponse format: ${instruction}` : "");
  const reviewKey = JSON.stringify([text, role, model, state?.auto]);
  const reviewing = review === reviewKey;
  const canReview = ready && !busy && !state?.busy && !!text.trim();

  if (!state) return <div className="mx-auto max-w-3xl py-10 text-sm text-muted" role={error ? "alert" : "status"}>
    {error ? <>{error} <button className={quiet} onClick={load}>Retry</button></> : <span className="flex items-center gap-2"><Loader2 aria-hidden className="h-4 w-4 animate-spin" />Loading</span>}</div>;

  const refine = () => guard(async () => {
    setReview(null);
    setRefined(null);
    setRefined(await team.refine(role, text.trim()));
  });
  const choose = (value: string) => {
    if (value !== text && original === null) setOriginal(text);
    setText(value);
    setRefined(null);
    setReview(JSON.stringify([value, role, model, state.auto]));
  };
  const changeRole = (next: TeamRole) => {
    setRole(next);
    setRefined(null);
    setReview(null);
  };
  const changeTab = (next: Tab) => {
    if (busy) return;
    setTab(next);
    if (next !== "all") changeRole(next);
  };
  const openReview = () => {
    if (!canReview) return;
    setRefined(null);
    setReview(reviewKey);
  };
  const send = () => guard(async () => {
    if (!canReview || !reviewing || !model || prompt.length > 4000) return;
    await team.send(role, prompt, original ?? undefined, model);
    setText(""); setOriginal(null); setRefined(null); setOverride("");
    setReview(null); setReplyStyle("standard");
    return await team.state();
  });
  const RoleIcon = ICON[role];
  const latest = state.messages.at(-1);
  const handoff = latest?.status === "done" && latest.reply.trim() && (latest.role === "lead" || latest.role === "developer")
    ? HANDOFFS[latest.role] : null;
  const draftHandoff = () => {
    if (!handoff || text.trim() || busy || state.busy) return;
    changeRole(handoff.next);
    setTab(handoff.next);
    setText(handoff.draft);
    setOriginal(null);
    setOverride("");
    setReplyStyle("standard");
    box.current?.focus();
  };

  return <div className="mx-auto flex min-h-[calc(100vh-6rem)] max-w-3xl flex-col">
    <header className="mb-2 flex items-center gap-1">
      <h1 className="mr-3 text-base font-semibold">Team</h1>
      <div role="tablist" aria-label="Roles" className="flex flex-1 flex-wrap gap-1"
        onKeyDown={e => {
          const order: Tab[] = ["all", ...ROLES];
          if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
          e.preventDefault();
          const next = order[(order.indexOf(tab) + (e.key === "ArrowRight" ? 1 : -1) + order.length) % order.length];
          changeTab(next);
          (e.currentTarget.children[order.indexOf(next)] as HTMLButtonElement).focus();
        }}>
        {(["all", ...ROLES] as Tab[]).map(id => { const Icon = ICON[id]; const n = id === "all" ? state.messages.length : counts[id];
          return <button key={id} role="tab" aria-label={n ? `${LABEL[id]} (${n})` : LABEL[id]} aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} title={LABEL[id]} onClick={() => changeTab(id)}
            className={`flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-accent ${tab === id ? "bg-surface-2 font-medium text-text" : "text-muted hover:bg-surface-2 hover:text-text"}`}>
            <Icon aria-hidden className="h-4 w-4" /><span className="hidden sm:inline">{LABEL[id]}</span>{n > 0 && <span className="text-xs text-muted">{n}</span>}</button>; })}
      </div>
      <button className={quiet} aria-label="Roles and models" title="Roles and models" aria-expanded={roles} onClick={() => setRoles(!roles)}><Settings2 aria-hidden className="h-4 w-4" /></button>
      <button className={quiet} aria-label="New session" title="New session" disabled={busy || state.busy}
        onClick={() => { if (window.confirm("Start a new session? The current conversation is saved to a file and the roles forget it.")) void guard(async () => {
          const next = await team.newSession();
          setReview(null); setRefined(null);
          return next;
        }); }}><Plus aria-hidden className="h-4 w-4" /></button>
    </header>

    {error && <p role="alert" className="mb-2 flex items-center gap-2 text-sm text-danger"><AlertCircle aria-hidden className="h-4 w-4" />{error}</p>}
    {!state.opencode_found && <p className="mb-2 flex items-center gap-2 text-sm"><AlertCircle aria-hidden className="h-4 w-4 text-warning" />OpenCode not found. Install it from opencode.ai, then reload.</p>}
    {state.opencode_found && !state.agents_ready && <p className="mb-2 flex items-center gap-2 text-sm"><Info aria-hidden className="h-4 w-4 text-muted" />The four roles are not set up here yet.
      <button className="cursor-pointer rounded-full bg-accent px-3 py-1 text-xs text-on-accent" disabled={busy} onClick={() => guard(team.setup)}>Create roles</button></p>}

    {roles && <section aria-label="Roles and models" className="mb-3 space-y-1 rounded-2xl bg-surface-2 p-3">
      {state.roles.map(r => { const Icon = ICON[r.id]; return <div key={r.id} className="flex items-center gap-2 text-sm">
        <Icon aria-hidden className="h-4 w-4 text-muted" /><label htmlFor={`m-${r.id}`} className="w-24">{LABEL[r.id]}</label>
        <select id={`m-${r.id}`} className="min-w-0 flex-1 cursor-pointer rounded-full bg-surface px-3 py-1 text-xs" value={r.model} disabled={busy}
          onChange={e => void guard(() => team.setModel(r.id, e.target.value))}>
          {state.models.map(m => <option key={m.id} value={m.id}>{m.id}{m.free ? "" : " (credits)"}</option>)}</select></div>; })}
      <button className={quiet} disabled={busy} onClick={() => guard(team.refreshModels)}><RefreshCw aria-hidden className="mr-1 inline h-3 w-3" />Refresh models</button>
    </section>}

    <div className="flex-1 space-y-6 overflow-auto py-4" aria-live="polite" aria-label="Conversation">
      {messages.length ? messages.map(m => <div key={m.id}>
        <Msg m={m} />
        {handoff && m.id === latest?.id && <button className={`${quiet} mt-2`} type="button"
          title={text.trim() ? "Finish or clear your current draft first" : "Prepare a draft without sending"}
          disabled={!!text.trim() || busy || state.busy} onClick={draftHandoff}>Draft handoff to {LABEL[handoff.next]}</button>}
      </div>) :
        <div className="flex h-full min-h-48 flex-col items-center justify-center gap-2 text-muted">{(() => { const I = ICON[tab]; return <I aria-hidden className="h-8 w-8 opacity-50" />; })()}
          <p className="text-sm">{tab === "all" ? "Say what you need" : `Nothing for ${LABEL[tab]} yet`}</p></div>}
      <div ref={bottom} />
    </div>

    <div className="sticky bottom-0 bg-bg pb-2 pt-1">
      {refined && <section className="mb-2 max-h-[40vh] overflow-auto rounded-2xl bg-surface-2 p-3" aria-label="Choose a prompt">
        <h2 className="px-2 text-sm font-medium">Choose a prompt</h2>
        <p className="px-2 py-1 text-xs text-muted">Refined locally. Check that the meaning is unchanged.
          {(refined as { role_style?: boolean }).role_style === false && " Plain cleanup, no role style."}</p>
        {refined.suggestions.map(s => <button key={s.kind} className="block w-full cursor-pointer rounded-xl px-2 py-2 text-left text-sm hover:bg-surface" onClick={() => choose(s.text)}>
          <span className="block text-xs font-medium text-muted">{REWRITE_LABELS[s.kind]}</span>{s.text}</button>)}
        <button className={quiet} onClick={() => choose(original ?? text)}>Keep my original</button>
      </section>}
      {reviewing && <section className="mb-2 space-y-2 rounded-2xl bg-surface-2 p-3" aria-label="Review prompt">
        <h2 className="text-sm font-medium">Review prompt</h2>
        <p className="text-xs text-muted">{LABEL[role]} · {model} · {state.auto ? "Edits and commands allowed" : "Read-only"}</p>
        <label className="flex items-center gap-2 text-xs text-muted">Reply style
          <select className="rounded-full bg-surface px-2 py-1 text-text" value={replyStyle} disabled={busy} onChange={e => setReplyStyle(e.target.value as ReplyStyle)}>
            {Object.entries(REPLY_STYLES).map(([id, choice]) => <option key={id} value={id}>{choice.label}</option>)}
          </select>
        </label>
        <p className="max-h-32 overflow-auto whitespace-pre-wrap break-words text-sm" aria-label="Prompt to send">{prompt}</p>
        {prompt.length > 4000 && <p className="text-xs text-danger">Shorten the prompt or pick Standard (4,000-character limit).</p>}
        <div className="flex flex-wrap items-center gap-2">
          <button className={quiet} disabled={busy} onClick={() => { setReview(null); box.current?.focus(); }}>Back to draft</button>
          <button className="btn-primary rounded-full" disabled={!canReview || !model || prompt.length > 4000} onClick={send}>Approve &amp; send</button>
        </div>
      </section>}
      {hints.length > 0 && <p className="mb-1 flex items-start gap-1.5 px-3 text-xs text-muted" aria-label="Hints"><Info aria-hidden className="mt-0.5 h-3 w-3 shrink-0" />{hints.join(" ")}</p>}
      <div className="rounded-3xl bg-surface-2 px-4 pb-2 pt-3">
        <label htmlFor="team-text" className="sr-only">Message</label>
        <textarea id="team-text" ref={box} rows={1} className="max-h-56 w-full resize-none bg-transparent text-sm outline-none placeholder:text-muted" maxLength={4000}
          value={text} disabled={busy} placeholder={`Message ${LABEL[role]}`} onChange={e => { setText(e.target.value); setRefined(null); setReview(null); }}
          onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && canReview) { e.preventDefault(); openReview(); } }} />
        <div className="mt-1 flex min-w-0 items-center gap-0.5 sm:gap-1">
          <label className={`${quiet} flex items-center gap-1`} title="Send to"><RoleIcon aria-hidden className="h-4 w-4" />
            <span className="sr-only">Send to</span>
            <select id="team-role" aria-label="Send to" className="w-16 cursor-pointer bg-transparent text-xs outline-none sm:w-auto" value={role} disabled={busy} onChange={e => changeRole(e.target.value as TeamRole)}>
              {state.roles.map(r => <option key={r.id} value={r.id}>{LABEL[r.id]}</option>)}</select></label>
          <label className={quiet} title="Model for this message">
            <span className="sr-only">Model for this message</span>
            <select id="team-override" aria-label="Model for this message" className="w-20 cursor-pointer truncate bg-transparent text-xs outline-none sm:w-auto sm:max-w-36" value={override} disabled={busy} onChange={e => { setOverride(e.target.value); setReview(null); }}>
              <option value="">{short(current?.model ?? "model")}</option>
              {state.models.filter(m => m.id !== current?.model).map(m => <option key={m.id} value={m.id}>{m.id}{m.free ? "" : " (credits)"}</option>)}</select></label>
          <button className={`${quiet} ${state.auto ? "text-accent" : ""}`} aria-pressed={state.auto} disabled={busy}
            aria-label={state.auto ? "Edits and commands allowed" : "Read-only"} title={state.auto ? "Edits and commands are allowed. Click to make read-only." : "Read-only. Click to allow edits and commands."}
            onClick={() => void guard(() => team.setAuto(!state.auto))}>{state.auto ? <Pencil aria-hidden className="h-4 w-4" /> : <Lock aria-hidden className="h-4 w-4" />}</button>
          <span className="min-w-0 flex-1" />
          <button className={`${quiet} flex items-center gap-1`} title="Refine with the local model (free, up to 2,000 characters)" disabled={busy || !text.trim() || text.length > 2000} onClick={refine}>
            {busy && !state.busy ? <Loader2 aria-hidden className="h-4 w-4 animate-spin" /> : <Sparkles aria-hidden className="h-4 w-4" />}Refine</button>
          <button className="grid h-8 w-8 cursor-pointer place-items-center rounded-full bg-accent text-on-accent disabled:cursor-default disabled:opacity-40" aria-label="Review draft"
            title="Review draft (Enter)" disabled={!canReview || reviewing} onClick={openReview}>
            {state.busy ? <Loader2 aria-hidden className="h-4 w-4 animate-spin" /> : <ArrowUp aria-hidden className="h-4 w-4" />}</button>
        </div>
      </div>
      {original !== null && <p className="px-4 pt-1 text-xs text-muted">Cleaned up. <button className="cursor-pointer underline" disabled={busy} onClick={() => { setText(original); setOriginal(null); setRefined(null); setReview(null); }}>Restore mine</button></p>}
    </div>
  </div>;
}
