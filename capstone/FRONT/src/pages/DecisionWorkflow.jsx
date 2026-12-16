import { Fragment, useState } from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, ClipboardCheck, Send, XCircle } from "lucide-react";
import { ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice, SelectField, StatusBadge } from "../components/WorkflowUi";
import {
  ACTION_OPTIONS,
  CHANNEL_OPTIONS,
  LIFECYCLE_OPTIONS,
  TIER_OPTIONS,
  newRequestId,
} from "../data/workflowOptions";
import NbaDecisionOverview from "../components/NbaDecisionOverview";
import { FlowSteps } from "./CrmInsights";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";
import { formatCount, formatCurrency } from "../utils/format";

const PAGE_SIZE = 20;

const STATUS_LABELS = {
  id: {
    PENDING: "Menunggu",
    APPROVED: "Disetujui",
    APPROVED_BLOCKED: "Disetujui, diblokir kebijakan",
    REJECTED: "Ditolak",
    EXECUTED: "Dieksekusi",
  },
  en: {
    PENDING: "Pending",
    APPROVED: "Approved",
    APPROVED_BLOCKED: "Approved, blocked by policy",
    REJECTED: "Rejected",
    EXECUTED: "Executed",
  },
};

function DecisionDetail({ item, isID, onChanged }) {
  const [outcome, setOutcome] = useState("ACCEPTED");
  const [transactionId, setTransactionId] = useState("");
  const [notes, setNotes] = useState("");
  const [message, setMessage] = useState(null);
  const executed = item.workflow_status === "EXECUTED";

  async function saveOutcome(event) {
    event.preventDefault();
    setMessage(null);
    try {
      await postApi(`/api/workflow/nba/decisions/${item.decision_id}/outcome`, {
        request_id: newRequestId(),
        outcome_status: outcome,
        related_transaction_id: transactionId.trim() || null,
        notes: notes.trim() || null,
      });
      setMessage({ tone: "success", text: isID ? "Hasil tercatat." : "Outcome recorded." });
      onChanged();
    } catch (error) {
      setMessage({ tone: "error", text: error.message });
    }
  }

  const [ovr, setOvr] = useState({ new_action: "NO_ACTION", new_channel: "", reason_code: "CUSTOMER_REQUEST", note: "" });
  async function override() {
    setMessage(null);
    try {
      await postApi(`/api/workflow/decisions/${item.decision_id}/override`, {
        request_id: newRequestId(), new_action: ovr.new_action, new_channel: ovr.new_channel || null,
        reason_code: ovr.reason_code, note: ovr.note,
      });
      setMessage({ tone: "success", text: isID ? "Override tercatat sebagai keputusan tertaut." : "Override recorded as a linked decision." });
      onChanged();
    } catch (error) {
      setMessage({ tone: "error", text: error.message });
    }
  }

  const lastExecution = item.executions?.[0];
  return (
    <div className="grid gap-4 bg-[#FAFBFD] px-4 py-4 lg:grid-cols-2">
      <div>
        <h4 className="text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
          {isID ? "Pemeriksaan kebijakan kontak" : "Contact-policy checks"}
        </h4>
        <ul className="mt-2 space-y-1.5 text-sm">
          {(item.policy?.checks || []).map((check) => (
            <li key={check.check} className="flex items-start gap-2">
              {check.passed ? (
                <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-[#16805D]" />
              ) : (
                <XCircle size={16} className="mt-0.5 shrink-0 text-[#B42318]" />
              )}
              <span>
                <strong className="font-semibold">{check.check}</strong> — {check.detail}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs leading-5 text-[#718198]">{item.reason_detail}</p>
        {item.approval && (
          <p className="mt-2 text-xs text-[#52677F]">
            {isID ? "Review terakhir" : "Latest review"}: {item.approval.status} · {item.approval.created_at} — {item.approval.reason}
          </p>
        )}
        {item.override && (
          <p className="mt-1 text-xs font-semibold text-[#5B3FD1]">
            Override: {item.original_action} → {item.override.new_action} ({item.override.reason_code}) — {item.override.note}
          </p>
        )}
        {!executed && (
          <div className="mt-3 rounded-md border border-dashed border-[#C9D6E5] bg-white p-3">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">{isID ? "Override manusia (dengan alasan)" : "Human override (with reason)"}</h4>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <SelectField label={isID ? "Aksi baru" : "New action"} value={ovr.new_action} onChange={(v) => setOvr((o) => ({ ...o, new_action: v }))} options={[...ACTION_OPTIONS, "NO_ACTION"]} />
              <SelectField label="Channel" value={ovr.new_channel} onChange={(v) => setOvr((o) => ({ ...o, new_channel: v }))} options={CHANNEL_OPTIONS} allLabel={isID ? "Tetap" : "Keep"} />
              <SelectField label={isID ? "Kode alasan" : "Reason code"} value={ovr.reason_code} onChange={(v) => setOvr((o) => ({ ...o, reason_code: v }))} options={["CUSTOMER_REQUEST", "CS_CONTEXT", "STRATEGY_CHANGE", "DATA_ISSUE", "OTHER"]} />
              <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">{isID ? "Justifikasi" : "Justification"}
                <input value={ovr.note} onChange={(e) => setOvr((o) => ({ ...o, note: e.target.value }))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal" />
              </label>
            </div>
            <button type="button" disabled={ovr.note.trim().length < 5} onClick={override} className="mt-2 rounded-md bg-[#5B3FD1] px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">
              {isID ? "Simpan override" : "Save override"}
            </button>
            <p className="mt-1 text-xs text-[#8290A1]">{isID ? "Override ke aksi yang diblokir consent/komplain/frekuensi ditolak dan tetap tercatat." : "Overrides to actions blocked by consent/complaint/frequency are refused and logged."}</p>
          </div>
        )}
        {lastExecution && (
          <p className="mt-1 text-xs text-[#52677F]">
            {isID ? "Eksekusi" : "Execution"}: {lastExecution.execution_status} · {lastExecution.execution_timestamp}
            {lastExecution.policy?.blocked_by?.length ? ` (${lastExecution.policy.blocked_by.join(", ")})` : ""}
          </p>
        )}
      </div>
      <form onSubmit={saveOutcome} className="grid gap-2">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
          {isID ? "Catat hasil (outcome)" : "Record outcome"}
        </h4>
        {!executed && (
          <p className="text-xs text-[#8290A1]">
            {isID ? "Hasil hanya bisa dicatat setelah keputusan dieksekusi." : "Outcomes can be recorded only after execution."}
          </p>
        )}
        <SelectField
          label={isID ? "Respons pelanggan" : "Customer response"}
          value={outcome}
          onChange={setOutcome}
          options={["ACCEPTED", "REJECTED", "IGNORED", "OPT_OUT"]}
        />
        <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
          {isID ? "ID transaksi terkait (opsional)" : "Related transaction ID (optional)"}
          <input value={transactionId} onChange={(e) => setTransactionId(e.target.value)} className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2 text-sm font-normal" />
        </label>
        <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
          {isID ? "Catatan" : "Notes"}
          <input value={notes} onChange={(e) => setNotes(e.target.value)} className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2 text-sm font-normal" />
        </label>
        {message && <Notice tone={message.tone}>{message.text}</Notice>}
        <button type="submit" disabled={!executed} className="justify-self-start rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
          {isID ? "Simpan hasil" : "Save outcome"}
        </button>
      </form>
    </div>
  );
}

export default function DecisionWorkflow({ language = "English", onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const labels = STATUS_LABELS[isID ? "id" : "en"];
  const [filters, setFilters] = useState({
    selected_action: "",
    recommended_channel: "",
    lifecycle_status: "",
    clv_tier: "",
    workflow_status: "PENDING",
    search: "",
  });
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState([]);
  const [expanded, setExpanded] = useState(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  const funnel = useApi("/api/workflow/funnel");
  const queue = useApi("/api/workflow/nba/queue", { ...filters, limit: PAGE_SIZE, offset });
  const items = queue.data?.items || [];
  const total = queue.data?.total;
  const stages = funnel.data?.stages || [];

  function updateFilter(key, value) {
    setFilters((current) => ({ ...current, [key]: value }));
    setOffset(0);
    setSelected([]);
  }

  function refresh() {
    queue.retry();
    funnel.retry();
  }

  async function review(status) {
    if (!selected.length) return;
    if (reason.trim().length < 5) {
      setMessage({ tone: "error", text: isID ? "Tulis alasan minimal 5 karakter." : "Enter a reason of at least 5 characters." });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const result = await postApi("/api/workflow/nba/review", {
        request_id: newRequestId(),
        decision_ids: selected,
        status,
        reason: reason.trim(),
      });
      setMessage({ tone: "success", text: result.message });
      setSelected([]);
      setReason("");
      refresh();
    } catch (error) {
      setMessage({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  async function execute() {
    if (!selected.length) return;
    setBusy(true);
    setMessage(null);
    try {
      const result = await postApi("/api/workflow/nba/execute", {
        request_id: newRequestId(),
        decision_ids: selected,
      });
      const d = result.data;
      const blocked = Object.entries(d.blocked_by || {}).map(([k, v]) => `${k}: ${v}`).join(", ");
      setMessage({
        tone: d.blocked ? "warn" : "success",
        text: isID
          ? `${d.executed} dieksekusi, ${d.blocked} diblokir kebijakan${blocked ? ` (${blocked})` : ""}, ${d.skipped_not_approved} belum disetujui.`
          : `${d.executed} executed, ${d.blocked} blocked by policy${blocked ? ` (${blocked})` : ""}, ${d.skipped_not_approved} not approved.`,
      });
      setSelected([]);
      refresh();
    } catch (error) {
      setMessage({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  const allSelected = items.length > 0 && items.every((item) => selected.includes(item.decision_id));

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="CRM · DECISION WORKFLOW"
        title={isID ? "Persetujuan & Eksekusi Keputusan" : "Decision Approval & Execution"}
        description={{
          id: "Pilih keputusan → setujui → eksekusi (otomatis dicek consent, komplain, frequency cap, jam tenang) → catat hasilnya.",
          en: "Select decisions → approve → execute (consent, complaint, frequency cap and quiet hours are checked) → record the outcome.",
        }}
      />
      <FlowSteps isID={isID} onNavigate={onNavigate} current="Decision Approval" />

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {stages.map((stage, index) => (
          <MetricCard
            key={stage.stage}
            tone={index === 0 ? "accent" : "default"}
            label={`${index + 1}. ${isID ? stage.label : stage.stage}`}
            value={formatCount(stage.count)}
            note={
              stage.stage === "APPROVED" && funnel.data
                ? `${formatCount(funnel.data.rejected)} ${isID ? "ditolak" : "rejected"}`
                : stage.stage === "EXECUTED" && funnel.data
                  ? `${formatCount(funnel.data.blocked_executions)} ${isID ? "diblokir kebijakan" : "blocked by policy"}`
                  : undefined
            }
          />
        ))}
      </div>
      <ApiState loading={funnel.loading && !funnel.data} error={funnel.error} retry={funnel.retry} language={language} />

      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <ClipboardCheck size={19} className="text-[#1455A0]" />
          <h2 className="font-semibold text-[#102A43]">{isID ? "Antrean keputusan" : "Decision queue"}</h2>
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
          <SelectField label={isID ? "Status alur" : "Workflow status"} value={filters.workflow_status} onChange={(v) => updateFilter("workflow_status", v)} allLabel={isID ? "Semua" : "All"} options={["PENDING", "APPROVED", "REJECTED", "EXECUTED"].map((v) => ({ value: v, label: labels[v] }))} />
          <SelectField label={isID ? "Aksi" : "Action"} value={filters.selected_action} onChange={(v) => updateFilter("selected_action", v)} allLabel={isID ? "Semua" : "All"} options={ACTION_OPTIONS} />
          <SelectField label="Channel" value={filters.recommended_channel} onChange={(v) => updateFilter("recommended_channel", v)} allLabel={isID ? "Semua" : "All"} options={CHANNEL_OPTIONS} />
          <SelectField label="Lifecycle" value={filters.lifecycle_status} onChange={(v) => updateFilter("lifecycle_status", v)} allLabel={isID ? "Semua" : "All"} options={LIFECYCLE_OPTIONS} />
          <SelectField label="CLV tier" value={filters.clv_tier} onChange={(v) => updateFilter("clv_tier", v)} allLabel={isID ? "Semua" : "All"} options={TIER_OPTIONS} />
          <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
            {isID ? "Cari GLD / CUST" : "Search GLD / CUST"}
            <input value={filters.search} onChange={(e) => updateFilter("search", e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2.5 text-sm font-normal" />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-end gap-3 rounded-lg bg-[#F7F9FC] p-3">
          <label className="grid min-w-64 flex-1 gap-1.5 text-xs font-semibold text-[#52677F]">
            {isID ? `Alasan review untuk ${selected.length} keputusan terpilih` : `Review reason for ${selected.length} selected decision(s)`}
            <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={isID ? "Contoh: consent WhatsApp ada, EV tinggi" : "e.g. WhatsApp opt-in, high EV"} className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2 text-sm font-normal" />
          </label>
          <button type="button" disabled={busy || !selected.length} onClick={() => review("APPROVED")} className="rounded-md bg-[#16805D] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
            {isID ? "Setujui" : "Approve"}
          </button>
          <button type="button" disabled={busy || !selected.length} onClick={() => review("REJECTED")} className="rounded-md bg-[#B42318] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
            {isID ? "Tolak" : "Reject"}
          </button>
          <button type="button" disabled={busy || !selected.length} onClick={execute} className="inline-flex items-center gap-1.5 rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
            <Send size={15} /> {isID ? "Eksekusi yang disetujui" : "Execute approved"}
          </button>
        </div>
        {message && <div className="mt-3"><Notice tone={message.tone}>{message.text}</Notice></div>}

        <div className="mt-4 overflow-x-auto">
          <ApiState loading={queue.loading} error={queue.error} retry={queue.retry} empty={queue.data && !items.length} language={language} />
          {items.length > 0 && (
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                <tr>
                  <th className="px-3 py-3">
                    <input type="checkbox" checked={allSelected} onChange={() => setSelected(allSelected ? [] : items.map((i) => i.decision_id))} aria-label="select all" />
                  </th>
                  <th className="px-3 py-3">Golden ID</th>
                  <th className="px-3 py-3">{isID ? "Aksi" : "Action"}</th>
                  <th className="px-3 py-3">Channel</th>
                  <th className="px-3 py-3">Lifecycle / CLV</th>
                  <th className="px-3 py-3">{isID ? "Nilai harapan" : "Expected value"}</th>
                  <th className="px-3 py-3">{isID ? "Kebijakan saat ini" : "Policy now"}</th>
                  <th className="px-3 py-3">{isID ? "Status alur" : "Workflow"}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <Fragment key={item.decision_id}>
                    <tr className="cursor-pointer border-t border-[#E3E8EF] hover:bg-[#FAFBFD]" onClick={() => setExpanded(expanded === item.decision_id ? null : item.decision_id)}>
                      <td className="px-3 py-3" onClick={(e) => e.stopPropagation()}>
                        <input type="checkbox" checked={selected.includes(item.decision_id)} onChange={() => setSelected((cur) => cur.includes(item.decision_id) ? cur.filter((x) => x !== item.decision_id) : [...cur, item.decision_id])} aria-label={item.golden_customer_id} />
                      </td>
                      <td className="px-3 py-3 font-mono text-xs">{item.golden_customer_id}<div className="text-[#8290A1]">{item.crm_customer_id}</div></td>
                      <td className="px-3 py-3">{item.selected_action}</td>
                      <td className="px-3 py-3">{item.recommended_channel}</td>
                      <td className="px-3 py-3">{item.lifecycle_status}<div className="text-xs text-[#8290A1]">{item.clv_tier}</div></td>
                      <td className="px-3 py-3">{item.expected_value >= 0 ? formatCurrency(item.expected_value) : "—"}</td>
                      <td className="px-3 py-3">
                        <StatusBadge value={item.policy?.status} />
                        {item.policy?.blocked_by?.length > 0 && <div className="mt-1 text-xs text-[#B42318]">{item.policy.blocked_by.join(", ")}</div>}
                      </td>
                      <td className="px-3 py-3"><StatusBadge value={item.workflow_status} label={labels[item.workflow_status]} /></td>
                    </tr>
                    {expanded === item.decision_id && (
                      <tr>
                        <td colSpan={8}><DecisionDetail item={item} isID={isID} onChanged={refresh} /></td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="mt-4 flex items-center justify-between text-xs text-[#718198]">
          <span>{total == null ? "—" : formatCount(total)} {isID ? "keputusan" : "decisions"}</span>
          <div className="flex gap-2">
            <button type="button" disabled={offset === 0 || queue.loading} onClick={() => setOffset((v) => Math.max(0, v - PAGE_SIZE))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="previous"><ArrowLeft size={15} /></button>
            <button type="button" disabled={total == null || offset + PAGE_SIZE >= total || queue.loading} onClick={() => setOffset((v) => v + PAGE_SIZE)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="next"><ArrowRight size={15} /></button>
          </div>
        </div>
      </section>

      <details className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <summary className="cursor-pointer font-semibold text-[#102A43]">{isID ? "Analisis keputusan NBA (distribusi aksi, alasan, kanal)" : "NBA decision analysis (actions, reasons, channels)"}</summary>
        <div className="mt-4"><NbaDecisionOverview language={language} /></div>
      </details>

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
          <h3 className="font-semibold text-[#102A43]">{isID ? "Aturan kebijakan kontak (rule.docx)" : "Contact-policy rules (rule.docx)"}</h3>
          <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-sm text-[#52677F]">
            {(funnel.data?.policy_rules || []).map((rule) => (
              <li key={rule.check}><strong>{rule.check}</strong> — {rule.rule}</li>
            ))}
          </ol>
        </div>
        <div className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
          <h3 className="font-semibold text-[#102A43]">{isID ? "Audit log terbaru" : "Recent audit log"}</h3>
          <ul className="mt-3 max-h-64 space-y-2 overflow-y-auto text-xs text-[#52677F]">
            {(funnel.data?.recent_audit || []).map((event) => (
              <li key={event.event_id} className="border-b border-[#EEF2F7] pb-2">
                <span className="font-semibold text-[#102A43]">{event.action}</span> · {event.entity_type} {event.entity_id.slice(0, 18)} · {event.actor_role} · {event.created_at.slice(0, 19).replace("T", " ")}
              </li>
            ))}
            {funnel.data && !(funnel.data.recent_audit || []).length && <li>{isID ? "Belum ada aktivitas." : "No activity yet."}</li>}
          </ul>
        </div>
      </section>
    </div>
  );
}
