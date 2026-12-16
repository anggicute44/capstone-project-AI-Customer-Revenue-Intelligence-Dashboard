import { useState } from "react";
import { Check, Rocket, ShieldCheck, Sparkles } from "lucide-react";
import { ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import OfferPicker from "../components/OfferPicker";
import { MetricCard, Notice, SelectField, StatusBadge } from "../components/WorkflowUi";
import { AudienceLog, MessageStep } from "../components/RiskFlow";
import { newRequestId } from "../data/workflowOptions";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";

/*
 * Retention Journey — one complete demo session (FRD):
 * at-risk customers (picked by CRM) -> create campaign -> audience filtered by
 * consent, frequency & complaint -> AI message draft approved/rejected -> exposure with
 * treatment vs control -> conversion & incremental revenue -> audit trail.
 * CRM only does step 1 (Churn Intelligence); everything here runs in Marketing.
 */

const T = (isID, id, en) => (isID ? id : en);
const STORAGE_KEY = "vteki.retentionJourney";
const CHANNELS = ["WhatsApp", "Email", "SMS", "Push Notification"];
const MIN_CONTROL = 30; // backend hides incremental numbers below this control size
const DATA_START = "2026-05-01";
const DATA_END = "2026-06-29";

const STEPS = [
  { key: "RISK_LIST", id: "Pelanggan berisiko", en: "At-risk customers", owner: "CRM" },
  { key: "CAMPAIGN", id: "Buat campaign", en: "Create campaign", owner: "Marketing" },
  { key: "AUDIENCE", id: "Saring consent, frekuensi & komplain", en: "Consent, frequency & complaint filter", owner: "Marketing" },
  { key: "MESSAGE", id: "Draf pesan AI", en: "AI message draft", owner: "Marketing" },
  { key: "EXPOSURE", id: "Treatment vs control", en: "Treatment vs control", owner: "Marketing" },
  { key: "RESULTS", id: "Konversi & revenue", en: "Conversion & revenue", owner: "Marketing" },
  { key: "AUDIT", id: "Audit trail", en: "Audit trail", owner: "Marketing" },
];

const ACTION_LABEL = {
  SENT_TO_MARKETING: ["CRM mengirim daftar pelanggan berisiko ke Marketing", "CRM sent the at-risk list to Marketing"],
  CREATED: ["Campaign dibuat dari daftar CRM", "Campaign created from the CRM list"],
  ELIGIBILITY_CHECKED: ["Audiens disaring: consent, komplain, holdout, frekuensi", "Audience filtered: consent, complaints, holdout, frequency"],
  USED_BY_CAMPAIGN: ["Daftar CRM ditandai terpakai", "CRM list marked as used"],
  FACT_PACKAGE_SET: ["Fact package (penawaran) ditetapkan", "Fact package (offer) set"],
  MESSAGE_FACTS_INCOMPLETE: ["Draf ditahan: fact package belum lengkap", "Draft held: fact package incomplete"],
  MESSAGE_DRAFTED: ["Draf pesan AI dibuat", "AI message draft generated"],
  MESSAGE_EDITED: ["Pesan diubah manual", "Message edited manually"],
  MESSAGE_APPROVED: ["Pesan disetujui manusia", "Message approved by a person"],
  MESSAGE_REJECTED: ["Pesan ditolak manusia", "Message rejected by a person"],
  MESSAGE_BLOCKED_BY_GUARDRAIL: ["Pesan diblokir guardrail", "Message blocked by guardrail"],
  INCENTIVE_ESCALATED: ["Diskon butuh persetujuan tambahan", "Discount escalated for approval"],
  INCENTIVE_APPROVED: ["Insentif disetujui", "Incentive approved"],
  INCENTIVE_REJECTED: ["Insentif ditolak", "Incentive rejected"],
  INCENTIVE_EXPIRED: ["Eskalasi insentif kedaluwarsa", "Incentive escalation expired"],
  SUBMITTED: ["Diajukan: audiens dibekukan & dibagi treatment/control", "Submitted: audience frozen & split treatment/control"],
  SECOND_REVIEWER: ["Penyetuju kedua tercatat", "Second reviewer recorded"],
  NBA_APPROVED: ["Keputusan NBA arm treatment disetujui", "Treatment-arm NBA decisions approved"],
  APPROVED: ["Campaign disetujui", "Campaign approved"],
  REJECTED: ["Campaign ditolak", "Campaign rejected"],
  NBA_EXECUTION: ["Eksposur dicatat (treatment saja)", "Exposure recorded (treatment only)"],
  LAUNCHED: ["Campaign diluncurkan", "Campaign launched"],
  RM_TASKS_CREATED: ["Pelanggan aksi telepon retensi diserahkan ke antrean Sales / RM", "Retention-call customers handed to the Sales / RM queue"],
  RM_TASK_UPDATED: ["Hasil telepon RM dicatat", "RM call result recorded"],
  COMPLETED: ["Campaign selesai", "Campaign completed"],
  CANCELLED: ["Campaign dibatalkan", "Campaign cancelled"],
};

const CHECK_LABEL = {
  CONSENT: ["Tanpa consent channel", "No channel consent"],
  COMPLAINT: ["Komplain terbuka", "Open complaint"],
  ELIGIBILITY: ["Holdout kampanye lain", "Held out elsewhere"],
  FREQUENCY_CAP: ["Batas frekuensi kontak", "Contact frequency cap"],
  ALREADY_CONTACTED: ["Sudah dihubungi", "Already contacted"],
};

function readStoredJourney() {
  try {
    const fromUrl = new URLSearchParams(window.location.search).get("journey");
    return fromUrl || window.sessionStorage.getItem(STORAGE_KEY) || null;
  } catch {
    return null;
  }
}

function storeJourney(id) {
  try {
    if (id) window.sessionStorage.setItem(STORAGE_KEY, id);
    else window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage can be unavailable (private mode); the session still works in memory.
  }
}

const shortMoney = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  if (Math.abs(n) >= 1e9) return `Rp ${(n / 1e9).toFixed(2)} M`;
  if (Math.abs(n) >= 1e6) return `Rp ${(n / 1e6).toFixed(1)} jt`;
  return formatCurrency(n);
};
const when = (iso) => (iso ? String(iso).slice(0, 19).replace("T", " ") : "—");
const checkLabel = (isID, key) => (CHECK_LABEL[key] ? T(isID, CHECK_LABEL[key][0], CHECK_LABEL[key][1]) : key);

function Field({ label, value, onChange, type = "text", hint, ...rest }) {
  return (
    <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
      {label}
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]" {...rest} />
      {hint && <span className="font-normal text-[#8290A1]">{hint}</span>}
    </label>
  );
}

function Stepper({ isID, doneUpTo, current }) {
  return (
    <ol className="grid gap-2 rounded-xl border border-[#E3E8EF] bg-white p-3 shadow-sm sm:grid-cols-4 xl:grid-cols-7">
      {STEPS.map((step, i) => {
        const done = i < doneUpTo;
        const active = step.key === current;
        return (
          <li key={step.key}>
            <a href={`#journey-${step.key}`}
              className={`flex h-full items-start gap-2 rounded-lg px-2.5 py-2 text-sm ${active ? "bg-[#1455A0] text-white" : done ? "bg-[#F0FAF5] text-[#16805D]" : "text-[#52677F] hover:bg-[#F3F8FE]"}`}>
              <span className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold ${active ? "bg-white text-[#1455A0]" : done ? "bg-[#16805D] text-white" : "bg-[#EEF2F7] text-[#4B5D73]"}`}>
                {done ? <Check size={12} /> : i + 1}
              </span>
              <span>
                <span className="block font-semibold leading-5">{T(isID, step.id, step.en)}</span>
                <span className={`block text-[11px] ${active ? "text-[#DCE9F8]" : "text-[#8290A1]"}`}>{step.owner}</span>
              </span>
            </a>
          </li>
        );
      })}
    </ol>
  );
}

function Section({ step, index, isID, status, children, action }) {
  const meta = STEPS.find((s) => s.key === step);
  return (
    <section id={`journey-${step}`} className="scroll-mt-24 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-[#102A43]">
          {index}. {T(isID, meta.id, meta.en)} <span className="ml-1 text-xs font-medium text-[#8290A1]">· {meta.owner}</span>
        </h2>
        <span className="flex items-center gap-2">{status}{action}</span>
      </div>
      <div className="mt-3">{children}</div>
    </section>
  );
}

/* ------------------------------------------------------------ start: steps 1-2 */

function CreateCampaignForm({ isID, list, onCreated }) {
  const [form, setForm] = useState({
    name: `Retensi — ${list.name}`.slice(0, 120), channel: "WhatsApp", offer_item_id: "",
    discount_pct: 15, valid_days: 14, branch_scope: "semua cabang", terms: "satu kali pakai per pelanggan",
    control_share: 0.2, window: "BACKTEST",
  });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));
  const share = Number(form.control_share);
  const expectedControl = Math.round((list.customers || 0) * (Number.isFinite(share) ? share : 0));
  const discount = Number(form.discount_pct);

  async function create() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi("/api/workflow/campaigns/from-risk-list", {
        request_id: newRequestId(), list_id: list.list_id,
        name: form.name.trim() || null, objective: "Mengaktifkan kembali pelanggan berisiko churn",
        offer_item_id: form.offer_item_id || null,
        discount_pct: form.discount_pct === "" ? null : discount,
        valid_days: form.valid_days === "" ? null : Number(form.valid_days),
        branch_scope: form.branch_scope.trim() || null, terms: form.terms.trim() || null,
        preferred_channel: form.channel, control_share: share, random_seed: 42,
        measurement_start: form.window === "BACKTEST" ? DATA_START : null,
        measurement_end: form.window === "BACKTEST" ? DATA_END : null,
      });
      onCreated(result.data.campaign_id);
    } catch (error) {
      setNotice(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">
        <Field label={T(isID, "Nama campaign", "Campaign name")} value={form.name} onChange={set("name")} maxLength={120} />
        <SelectField label={T(isID, "Channel utama", "Preferred channel")} value={form.channel} onChange={set("channel")} options={CHANNELS} />
        <OfferPicker isID={isID} value={form.offer_item_id} onChange={set("offer_item_id")} />
        <Field label={T(isID, "Diskon %", "Discount %")} type="number" min={0} max={20} value={form.discount_pct} onChange={set("discount_pct")}
          hint={T(isID, "Maks 20% agar tidak perlu eskalasi ke peran lain.", "Max 20% so no escalation to another role is needed.")} />
        <Field label={T(isID, "Berlaku (hari)", "Valid (days)")} type="number" min={1} max={90} value={form.valid_days} onChange={set("valid_days")} />
        <Field label={T(isID, "Cabang", "Branches")} value={form.branch_scope} onChange={set("branch_scope")} />
        <Field label={T(isID, "Syarat", "Terms")} value={form.terms} onChange={set("terms")} />
        <SelectField label={T(isID, "Porsi control (holdout)", "Control share (holdout)")} value={String(form.control_share)} onChange={set("control_share")}
          options={["0.1", "0.2", "0.3", "0.4", "0.5"].map((v) => ({ value: v, label: `${Math.round(Number(v) * 100)}%` }))} />
        <SelectField label={T(isID, "Jendela pengukuran", "Measurement window")} value={form.window} onChange={set("window")}
          options={[
            { value: "BACKTEST", label: T(isID, `Uji mundur ${DATA_START} s.d. ${DATA_END} (angka langsung muncul)`, `Backtest ${DATA_START} to ${DATA_END} (numbers right away)`) },
            { value: "LIVE", label: T(isID, "Live: 30 hari sejak launch (tunggu data baru)", "Live: 30 days from launch (needs new data)") },
          ]} />
      </div>
      {expectedControl < MIN_CONTROL && (
        <Notice tone="warn">{T(isID,
          `Perkiraan grup control hanya ±${expectedControl} pelanggan (< ${MIN_CONTROL}). Hasil akan berlabel OBSERVED_ONLY dan revenue inkremental tidak dihitung. Naikkan porsi control atau minta CRM mengirim daftar lebih besar.`,
          `Expected control group is only ±${expectedControl} customers (< ${MIN_CONTROL}). Results will be OBSERVED_ONLY with no incremental revenue. Raise the control share or ask CRM for a larger list.`)}</Notice>
      )}
      {discount > 20 && <Notice tone="warn">{T(isID, "Diskon di atas 20% butuh persetujuan peran lain dan akan menahan pengajuan.", "Discounts above 20% need another role's approval and will hold the submission.")}</Notice>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy || !form.offer_item_id} onClick={create} className="rounded-md bg-[#1455A0] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
          {busy ? T(isID, "Membuat…", "Creating…") : T(isID, "Buat campaign & saring audiens", "Create campaign & filter audience")}
        </button>
        <span className="text-xs text-[#718198]">{T(isID, "Audiens langsung disaring consent, frekuensi & komplain (langkah 3). Belum ada pesan yang dikirim.", "The audience is filtered by consent, frequency & complaints right away (step 3). Nothing is sent.")}</span>
      </div>
      {notice && <Notice tone="error">{notice}</Notice>}
    </div>
  );
}

function StartSession({ isID, onChoose, onNavigate }) {
  const lists = useApi("/api/workflow/risk-lists", { status: "OPEN" });
  const sessions = useApi("/api/workflow/journeys");
  const [selected, setSelected] = useState(null);
  const open = lists.data?.items || [];
  const list = open.find((l) => l.list_id === selected) || null;
  const previous = sessions.data?.items || [];

  return (
    <>
      <Stepper isID={isID} doneUpTo={0} current={list ? "CAMPAIGN" : "RISK_LIST"} />
      <Section step="RISK_LIST" index={1} isID={isID} status={<StatusBadge value={open.length ? "SUBMITTED" : "DRAFT"} label={T(isID, `${open.length} daftar menunggu`, `${open.length} lists waiting`)} />}>
        <p className="text-sm text-[#52677F]">{T(isID,
          "Daftar pelanggan berisiko dipilih dan dikirim oleh CRM dari menu Churn Intelligence. Marketing hanya memakainya; isinya tidak bisa diubah di sini.",
          "CRM picks and sends at-risk customers from Churn Intelligence. Marketing only uses the list; it cannot be changed here.")}</p>
        <ApiState loading={lists.loading} error={lists.error} retry={lists.retry} />
        {lists.data && !open.length && (
          <div className="mt-3"><Notice tone="warn">{T(isID,
            "Belum ada daftar baru dari CRM. Ganti peran ke CRM (kanan atas) → Churn Intelligence → kirim pelanggan berisiko, lalu kembali ke halaman ini sebagai Marketing.",
            "No new list from CRM. Switch to the CRM role (top right) → Churn Intelligence → send at-risk customers, then come back here as Marketing.")}</Notice></div>
        )}
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {open.map((l) => (
            <button key={l.list_id} type="button" onClick={() => setSelected(l.list_id)}
              className={`rounded-lg border p-3 text-left ${selected === l.list_id ? "border-[#1455A0] bg-[#F3F8FE]" : "border-[#E3E8EF] hover:border-[#BFD8F2]"}`}>
              <p className="font-medium text-[#102A43]">{l.name}</p>
              <p className="mt-1 text-xs text-[#718198]">
                <span className="font-mono">{l.list_id}</span> · {formatCount(l.customers)} {T(isID, "pelanggan", "customers")} · {T(isID, "rata-rata churn", "avg churn")} {formatPercent(l.avg_churn_prob)} · CLV {shortMoney(l.clv_total)}
              </p>
              <p className="mt-1 text-xs text-[#8290A1]">{T(isID, "Dikirim", "Sent")} {when(l.created_at)} · {String(l.created_by_role).toUpperCase()}{l.note ? ` · ${l.note}` : ""}</p>
            </button>
          ))}
        </div>
      </Section>

      <Section step="CAMPAIGN" index={2} isID={isID} status={<StatusBadge value="DRAFT" label={list ? T(isID, "Isi lalu buat", "Fill in and create") : T(isID, "Pilih daftar dulu", "Pick a list first")} />}>
        {list
          ? <CreateCampaignForm key={list.list_id} isID={isID} list={list} onCreated={onChoose} />
          : <p className="text-sm text-[#718198]">{T(isID, "Pilih satu daftar dari CRM di langkah 1.", "Pick one CRM list in step 1.")}</p>}
      </Section>

      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold text-[#102A43]">{T(isID, "Lanjutkan sesi sebelumnya", "Resume an earlier session")}</h2>
          <button type="button" onClick={() => onNavigate?.("Campaign Approval")} className="text-sm font-semibold text-[#1455A0]">{T(isID, "Semua campaign →", "All campaigns →")}</button>
        </div>
        <ApiState loading={sessions.loading} error={sessions.error} retry={sessions.retry} />
        {sessions.data && !previous.length && <p className="mt-2 text-sm text-[#718198]">{T(isID, "Belum ada sesi.", "No sessions yet.")}</p>}
        <ul className="mt-3 divide-y divide-[#E3E8EF]">
          {previous.map((s) => (
            <li key={s.campaign_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span className="text-sm text-[#102A43]">{s.name} <span className="ml-1 font-mono text-xs text-[#8290A1]">{s.campaign_id}</span></span>
              <span className="flex items-center gap-2">
                <StatusBadge value={s.status} />
                <button type="button" onClick={() => onChoose(s.campaign_id)} className="rounded-md border border-[#1455A0] px-3 py-1.5 text-xs font-semibold text-[#1455A0]">{T(isID, "Buka", "Open")}</button>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

/* ------------------------------------------------------------ steps 3, 5, 6, 7 */

function EligibilityDetail({ isID, listId, channel }) {
  const check = useApi(`/api/workflow/risk-lists/${listId}/eligibility`, { preferred_channel: channel || "WhatsApp" });
  const rows = check.data?.rows || [];
  return (
    <div className="mt-2">
      <ApiState loading={check.loading} error={check.error} retry={check.retry} />
      {rows.length > 0 && (
        <div className="max-h-72 overflow-auto rounded-lg border border-[#E3E8EF]">
          <table className="w-full min-w-[560px] text-left text-xs">
            <thead className="sticky top-0 bg-[#F7F9FC] font-semibold uppercase text-[#5A6B80]">
              <tr><th className="px-2 py-2">{T(isID, "Pelanggan", "Customer")}</th><th className="px-2 py-2">Churn</th><th className="px-2 py-2">Channel</th><th className="px-2 py-2">Status</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.crm_customer_id} className="border-t border-[#E3E8EF]">
                  <td className="px-2 py-1.5">{r.customer_name || r.crm_customer_id}<span className="ml-1 font-mono text-[#8290A1]">{r.golden_customer_id}</span></td>
                  <td className="px-2 py-1.5">{formatPercent(r.churn_prob)}</td>
                  <td className="px-2 py-1.5">{r.channel}</td>
                  <td className="px-2 py-1.5">{r.eligible
                    ? <StatusBadge value="ALLOWED" label={T(isID, "Lolos", "Eligible")} />
                    : <StatusBadge value="BLOCKED" label={r.blocked_by.map((k) => checkLabel(isID, k)).join(", ")} />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function AudienceSection({ isID, journey }) {
  const [showRows, setShowRows] = useState(false);
  const elig = journey.eligibility;
  const campaign = journey.campaign;
  const frozen = ["LAUNCHED", "COMPLETED"].includes(campaign.status);
  if (!elig) {
    return <p className="text-sm text-[#718198]">{T(isID, "Campaign ini tidak berasal dari daftar CRM, jadi tidak ada hasil saringan tersimpan.", "This campaign did not start from a CRM list, so no stored filter result exists.")}</p>;
  }
  const reasons = Object.entries(elig.blocked_by || {});
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricCard label={T(isID, "Dikirim CRM", "Sent by CRM")} value={formatCount(elig.customers)} />
        <MetricCard tone="accent" label={T(isID, "Lolos saringan", "Passed the filter")} value={formatCount(elig.eligible)} />
        <MetricCard label={T(isID, "Dikeluarkan", "Excluded")} value={formatCount(elig.customers - elig.eligible)} />
        <MetricCard label={T(isID, "Alasan dikeluarkan", "Exclusion reasons")} value={reasons.length || "0"}
          note={reasons.map(([k, v]) => `${checkLabel(isID, k)}: ${v}`).join(" · ") || T(isID, "Semua lolos", "All passed")} />
      </div>
      <p className="mt-2 text-xs text-[#718198]">{T(isID,
        "Aturan: wajib consent untuk channel yang dipakai, tidak punya komplain terbuka (prioritas apa pun — lebih ketat dari NBA, yang hanya mengecualikan komplain High), tidak di-holdout kampanye lain, dan belum melewati batas frekuensi kontak. Jam tenang dicek saat launch.",
        "Rules: consent for the channel used, no open complaint of any priority (stricter than NBA, which only excludes High complaints), not held out by another campaign, and under the contact-frequency cap. Quiet hours are checked at launch.")}</p>
      {!frozen && (
        <button type="button" onClick={() => setShowRows((v) => !v)} className="mt-2 text-sm font-semibold text-[#1455A0]">
          {showRows ? T(isID, "Sembunyikan per pelanggan", "Hide per-customer results") : T(isID, "Lihat hasil per pelanggan (dicek ulang sekarang)", "See per-customer results (re-checked now)")}
        </button>
      )}
      {showRows && !frozen && <EligibilityDetail isID={isID} listId={elig.risk_list_id} channel={campaign.target?.preferred_channel} />}
    </>
  );
}

function ExposureSection({ isID, journey, onChanged }) {
  const campaign = journey.campaign;
  const exp = journey.exposure;
  const [comment, setComment] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const messageOk = ["APPROVED", "MANUAL"].includes(campaign.message_status);

  async function act(path, body) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi(`/api/workflow/campaigns/${campaign.campaign_id}/${path}`, body);
      const ex = result.data?.execution;
      const rm = ex?.rm_tasks ? ` · ${T(isID, "ke antrean RM", "to the RM queue")}: ${ex.rm_tasks}` : "";
      setNotice({ tone: "success", text: ex ? `${result.message} ${T(isID, "Terkirim", "Exposed")}: ${ex.executed} · ${T(isID, "diblokir", "blocked")}: ${ex.blocked}${rm}.` : result.message });
      setComment("");
      onChanged();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  const split = exp.treatment_customers + exp.control_customers > 0;
  return (
    <>
      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-lg border border-[#BFD8F2] bg-[#F3F8FE] p-4">
          <StatusBadge value="TREATMENT" />
          <p className="mt-2 text-2xl font-semibold text-[#102A43]">{split ? formatCount(exp.treatment_customers) : "—"}</p>
          <p className="text-xs text-[#52677F]">{exp.rm_routed
            ? <>{T(isID, "Pesan", "Message")} <strong>{formatCount(exp.treatment_customers - exp.rm_routed)}</strong> · {T(isID, "telepon RM", "RM call")} <strong>{formatCount(exp.rm_routed)}</strong></>
            : T(isID, "Menerima pesan", "Receive the message")} · {T(isID, "terekspos", "exposed")} <strong>{formatCount(exp.treatment_exposed)}</strong>{exp.treatment_blocked ? ` · ${T(isID, "diblokir", "blocked")} ${formatCount(exp.treatment_blocked)}` : ""}</p>
        </div>
        <div className="rounded-lg border border-[#E3E8EF] bg-[#F7F9FC] p-4">
          <StatusBadge value="CONTROL" />
          <p className="mt-2 text-2xl font-semibold text-[#102A43]">{split ? formatCount(exp.control_customers) : "—"}</p>
          <p className="text-xs text-[#52677F]">{T(isID, "Holdout: sengaja tidak dihubungi, jadi pembanding", "Holdout: deliberately not contacted, the comparison group")} · {T(isID, "terekspos", "exposed")} <strong>{formatCount(exp.control_exposed)}</strong></p>
        </div>
      </div>
      <p className="mt-2 text-xs text-[#718198]">{T(isID,
        `Pembagian acak terkunci (seed ${campaign.random_seed}, control ${Math.round(campaign.control_share * 100)}%) saat campaign diajukan. Saat launch hanya arm treatment yang dicatat sebagai eksposur. Pelanggan treatment yang aksi NBA-nya telepon retensi (RETENTION_CALL_OFFER) diserahkan ke antrean Sales / RM, bukan dikirimi pesan.`,
        `The random split is locked (seed ${campaign.random_seed}, control ${Math.round(campaign.control_share * 100)}%) at submission. Launch records exposure for the treatment arm only. Treatment customers whose NBA action is a retention call (RETENTION_CALL_OFFER) go to the Sales / RM queue instead of the message.`)}</p>

      <div className="mt-4 space-y-3">
        {["DRAFT", "REJECTED"].includes(campaign.status) && (
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" disabled={busy || !messageOk} onClick={() => act("submit")} className="rounded-md bg-[#1455A0] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
              {T(isID, "a. Ajukan: bekukan audiens & bagi treatment / control", "a. Submit: freeze audience & split treatment / control")}
            </button>
            {!messageOk && <span className="text-xs font-semibold text-[#B45309]">{T(isID, "Setujui pesan di langkah 4 dulu.", "Approve the message in step 4 first.")}</span>}
            {campaign.status === "REJECTED" && <span className="text-xs text-[#B42318]">{T(isID, "Campaign ditolak", "Campaign rejected")}: {campaign.review_comment}</span>}
          </div>
        )}
        {campaign.status === "SUBMITTED" && (
          <div className="rounded-lg border border-[#F1D6A8] bg-[#FFF8EF] p-3">
            <p className="text-sm font-semibold text-[#87521A]">{T(isID, "b. Persetujuan campaign oleh penyetuju kedua di Marketing", "b. Campaign approval by a second Marketing reviewer")}</p>
            <p className="mt-1 text-xs text-[#87521A]">{T(isID, "Pembuat tidak boleh menyetujui sendiri. Pada akun demo bersama, tulis nama penyetuju; nama itu masuk audit trail.", "Creators cannot approve their own campaign. On the shared demo account, enter the reviewer's name; it goes into the audit trail.")}</p>
            <div className="mt-2 grid gap-2 md:grid-cols-[1fr_2fr_auto_auto] md:items-end">
              <Field label={T(isID, "Nama penyetuju", "Reviewer name")} value={reviewer} onChange={setReviewer} placeholder="mis. Rina — Marketing Manager" maxLength={80} />
              <Field label={T(isID, "Komentar", "Comment")} value={comment} onChange={setComment} placeholder={T(isID, "mis. Audiens & holdout 20% sudah dicek", "e.g. Audience & 20% holdout checked")} />
              <button type="button" disabled={busy || comment.trim().length < 3 || reviewer.trim().length < 3}
                onClick={() => act("review", { approve: true, comment, reviewer_name: reviewer.trim() })}
                className="rounded-md bg-[#16805D] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">{T(isID, "Setujui", "Approve")}</button>
              <button type="button" disabled={busy || comment.trim().length < 3 || reviewer.trim().length < 3}
                onClick={() => act("review", { approve: false, comment, reviewer_name: reviewer.trim() })}
                className="rounded-md bg-[#B42318] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">{T(isID, "Tolak", "Reject")}</button>
            </div>
          </div>
        )}
        {campaign.status === "APPROVED" && (
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" disabled={busy} onClick={() => act("launch")} className="inline-flex items-center gap-1.5 rounded-md bg-[#16805D] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
              <Rocket size={15} /> {T(isID, "c. Launch: kirim ke treatment, tahan control", "c. Launch: send to treatment, hold control")}
            </button>
            {exp.quiet_hours_now && <span className="text-xs font-semibold text-[#B45309]">{T(isID, `Sekarang jam tenang (${exp.quiet_hours}); launch akan ditolak sampai 08:00 WIB.`, `Quiet hours now (${exp.quiet_hours}); launch is refused until 08:00 WIB.`)}</span>}
          </div>
        )}
        {["LAUNCHED", "COMPLETED"].includes(campaign.status) && (
          <Notice tone="success">{T(isID, `Diluncurkan ${when(campaign.launched_at)}. Treatment terekspos ${formatCount(exp.treatment_exposed)}, control tidak dihubungi.`, `Launched ${when(campaign.launched_at)}. Treatment exposed ${formatCount(exp.treatment_exposed)}, control not contacted.`)}
            {exp.rm_tasks > 0 && T(isID,
              ` ${formatCount(exp.rm_tasks)} pelanggan diserahkan ke antrean telepon RM (role Sales → RM Call Queue): ${formatCount(exp.rm_contacted)} sudah dihubungi, ${formatCount(exp.rm_open)} belum.`,
              ` ${formatCount(exp.rm_tasks)} customers were handed to the RM call queue (Sales role → RM Call Queue): ${formatCount(exp.rm_contacted)} contacted, ${formatCount(exp.rm_open)} still open.`)}</Notice>
        )}
      </div>
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
    </>
  );
}

function ResultsSection({ isID, journey }) {
  const [showLog, setShowLog] = useState(false);
  const data = journey.results;
  if (!data) {
    return <p className="text-sm text-[#718198]">{T(isID, "Konversi dan revenue inkremental muncul setelah campaign diluncurkan (langkah 5c).", "Conversion and incremental revenue appear after launch (step 5c).")}</p>;
  }
  const arms = Object.fromEntries((data.arms || []).map((a) => [a.arm, a]));
  const t = arms.TREATMENT;
  const c = arms.CONTROL;
  const cmp = data.comparison;
  const hasNumbers = ["LIVE", "BACKTEST", "PARTIAL_DATA"].includes(data.mode);
  const modeNote = {
    AWAITING_DATA: T(isID, `Jendela ${data.measurement_start} s.d. ${data.measurement_end}, data transaksi baru sampai ${data.data_available_until}. Angka muncul otomatis setelah transaksi baru dimuat.`, `Window ${data.measurement_start} to ${data.measurement_end}; transactions end ${data.data_available_until}. Numbers appear once new transactions are loaded.`),
    BACKTEST: T(isID, "Uji mundur: jendela ukur sebelum campaign dibuat, jadi selisih treatment vs control di sini adalah cek keseimbangan grup (A/A), bukan dampak campaign.", "Backtest: the window precedes the campaign, so the treatment vs control difference is a group-balance (A/A) check, not campaign impact."),
    PARTIAL_DATA: T(isID, "Jendela ukur baru sebagian tertutup data transaksi.", "The window is only partly covered by transactions."),
    LIVE: T(isID, "Treatment vs control pada transaksi setelah launch.", "Treatment vs control on transactions after launch."),
  }[data.mode] || data.mode_note;
  const noConversions = hasNumbers && t && c && t.converted + c.converted === 0;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-xs text-[#52677F]">
        <StatusBadge value={data.mode} />
        <StatusBadge value={data.measurement_label === "INCREMENTAL" ? "ALLOWED" : "SUBMITTED"} label={data.measurement_label} />
        <span>{T(isID, "Jendela ukur", "Window")}: {data.measurement_start} → {data.measurement_end} · {T(isID, "data s.d.", "data to")} {data.data_available_until}</span>
      </div>
      {hasNumbers && t && c && (
        <>
          <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <MetricCard label={T(isID, "Konversi treatment", "Treatment conversion")} value={formatPercent(t.conversion_rate)} note={`${formatCount(t.converted)} / ${formatCount(t.customers)} · ${shortMoney(t.revenue)}`} />
            <MetricCard label={T(isID, "Konversi control", "Control conversion")} value={formatPercent(c.conversion_rate)} note={`${formatCount(c.converted)} / ${formatCount(c.customers)} · ${shortMoney(c.revenue)}`} />
            <MetricCard label={T(isID, "Konversi inkremental", "Incremental conversion")}
              value={cmp ? `${cmp.conversion_lift_pp >= 0 ? "+" : ""}${cmp.conversion_lift_pp.toFixed(1)} pp` : "—"}
              note={cmp ? `CI95 ${cmp.incremental_conversion_ci95_pp?.join(" s.d. ")} pp${cmp.p_value != null ? ` · p = ${cmp.p_value.toFixed(3)}` : ""}` : data.incremental_hidden_reason || ""} />
            <MetricCard tone="accent" label={T(isID, "Revenue inkremental", "Incremental revenue")}
              value={cmp ? shortMoney(cmp.incremental_revenue_estimate) : "—"}
              note={cmp ? T(isID, `(revenue/pelanggan treatment − control) × ${formatCount(t.customers)}`, `(revenue/customer treatment − control) × ${formatCount(t.customers)}`) : ""} />
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase text-[#5A6B80]">
                <tr>{[T(isID, "Arm", "Arm"), T(isID, "Pelanggan", "Customers"), T(isID, "Terekspos", "Exposed"), T(isID, "Konversi", "Converted"), T(isID, "Revenue bersih", "Net revenue"), T(isID, "Revenue / pelanggan", "Revenue / customer")].map((h) => <th key={h} className="px-3 py-2">{h}</th>)}</tr>
              </thead>
              <tbody>
                {[t, c].map((a) => (
                  <tr key={a.arm} className="border-t border-[#E3E8EF]">
                    <td className="px-3 py-2"><StatusBadge value={a.arm} /></td>
                    <td className="px-3 py-2">{formatCount(a.customers)}</td>
                    <td className="px-3 py-2">{formatCount(a.executed)}</td>
                    <td className="px-3 py-2">{formatCount(a.converted)} ({formatPercent(a.conversion_rate)})</td>
                    <td className="px-3 py-2">{formatCurrency(a.revenue)}</td>
                    <td className="px-3 py-2">{formatCurrency(a.revenue_per_customer)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {noConversions && <div className="mt-3"><Notice tone="warn">{T(isID,
        "Tidak ada pelanggan di kedua grup yang bertransaksi pada jendela ukur. Ini wajar untuk pelanggan dengan peluang churn paling tinggi (umumnya sudah berhenti belanja). Untuk demo dengan angka, minta CRM mengirim daftar dengan rentang churn lebih rendah.",
        "No customer in either group transacted in the window. That is expected for the very highest churn scores (most have stopped buying). For a demo with numbers, ask CRM for a list with a lower churn band.")}</Notice></div>}
      <p className="mt-3 text-xs text-[#718198]">{modeNote} {T(isID,
        "Konversi = minimal satu transaksi selesai di jendela ukur. Revenue = pendapatan kotor dikurangi refund tercatat, bukan laba. Hanya selisih terhadap control yang boleh disebut dampak campaign.",
        "Conversion = at least one completed transaction in the window. Revenue = gross minus recorded refunds, not profit. Only the difference to control counts as campaign impact.")}</p>
      <button type="button" onClick={() => setShowLog((v) => !v)} className="mt-2 text-sm font-semibold text-[#1455A0]">
        {showLog ? T(isID, "Sembunyikan log audiens", "Hide audience log") : T(isID, "Lihat log audiens per pelanggan", "See per-customer audience log")}
      </button>
      {showLog && <AudienceLog isID={isID} campaignId={journey.campaign.campaign_id} />}
    </>
  );
}

function detailText(isID, event) {
  const d = event.detail || {};
  const parts = [];
  if (d.customers != null && d.eligible != null) parts.push(`${d.eligible}/${d.customers} ${T(isID, "lolos", "eligible")}`);
  else if (d.customers != null) parts.push(`${d.customers} ${T(isID, "pelanggan", "customers")}`);
  if (d.blocked_by && Object.keys(d.blocked_by).length && !Array.isArray(d.blocked_by)) {
    parts.push(Object.entries(d.blocked_by).map(([k, v]) => `${checkLabel(isID, k)} ${v}`).join(", "));
  }
  if (d.executed != null) parts.push(`${T(isID, "terekspos", "exposed")} ${d.executed} · ${T(isID, "diblokir", "blocked")} ${d.blocked ?? 0}`);
  if (d.decisions != null) parts.push(`${d.decisions} ${T(isID, "keputusan", "decisions")}`);
  if (d.tasks != null) parts.push(`${d.tasks} ${T(isID, "tugas telepon RM", "RM call tasks")}`);
  if (d.task_id && d.customer) parts.push(d.customer);
  if (d.result) parts.push(`${T(isID, "hasil", "result")}: ${d.result}`);
  if (d.reviewer_name) parts.push(`${T(isID, "penyetuju", "reviewer")}: ${d.reviewer_name}`);
  if (d.from && d.to) parts.push(`${d.from} → ${d.to}`);
  if (d.tone) parts.push(`${T(isID, "nada", "tone")}: ${d.tone}`);
  if (d.blocked_terms?.length) parts.push(`guardrail: ${d.blocked_terms.join(", ")}`);
  if (d.comment) parts.push(`“${d.comment}”`);
  if (d.note && !d.comment) parts.push(`“${d.note}”`);
  return parts.join(" · ");
}

function AuditSection({ isID, journey, onNavigate }) {
  const trail = journey.trail || [];
  return (
    <>
      <p className="text-sm text-[#52677F]">{T(isID,
        `${trail.length} kejadian tercatat append-only, dari daftar CRM sampai launch. Setiap baris menyimpan peran pelaku dan waktunya.`,
        `${trail.length} append-only events, from the CRM list to launch. Each row keeps the actor's role and time.`)}</p>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase text-[#5A6B80]">
            <tr>{[T(isID, "Waktu (UTC)", "Time (UTC)"), T(isID, "Peran", "Role"), T(isID, "Kejadian", "Event"), T(isID, "Detail", "Detail")].map((h) => <th key={h} className="px-3 py-2">{h}</th>)}</tr>
          </thead>
          <tbody>
            {trail.map((e) => (
              <tr key={e.event_id} className="border-t border-[#E3E8EF] align-top">
                <td className="whitespace-nowrap px-3 py-2 font-mono text-xs text-[#52677F]">{when(e.created_at)}</td>
                <td className="px-3 py-2"><StatusBadge value={e.actor_role === "crm" ? "SUBMITTED" : "APPROVED"} label={String(e.actor_role).toUpperCase()} /></td>
                <td className="px-3 py-2 text-[#102A43]">{ACTION_LABEL[e.action] ? T(isID, ACTION_LABEL[e.action][0], ACTION_LABEL[e.action][1]) : e.action}<span className="ml-1 font-mono text-[10px] text-[#A0AEC0]">{e.action}</span></td>
                <td className="px-3 py-2 text-xs text-[#52677F]">{detailText(isID, e)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" onClick={() => onNavigate?.("Audit & Logs")} className="mt-2 text-sm font-semibold text-[#1455A0]">{T(isID, "Buka Audit & Logs lengkap →", "Open full Audit & Logs →")}</button>
    </>
  );
}

/* ------------------------------------------------------------ one session */

function JourneyView({ isID, campaignId, onReset, onNavigate }) {
  const journey = useApi(`/api/workflow/campaigns/${campaignId}/journey`);
  const data = journey.data;
  if (!data) {
    return (
      <div className="space-y-3">
        <ApiState loading={journey.loading} error={journey.error} retry={journey.retry} />
        {journey.error && <button type="button" onClick={onReset} className="text-sm font-semibold text-[#1455A0]">{T(isID, "Mulai sesi baru", "Start a new session")}</button>}
      </div>
    );
  }
  const campaign = data.campaign;
  const refresh = journey.retry;
  const stageIndex = STEPS.findIndex((s) => s.key === data.stage);
  const launched = ["LAUNCHED", "COMPLETED"].includes(campaign.status);
  const doneUpTo = launched ? STEPS.length : stageIndex;
  const current = launched ? "AUDIT" : data.stage;
  const msgBadge = { AI_DRAFT: "SUBMITTED", APPROVED: "ALLOWED", MANUAL: "ALLOWED", REJECTED: "BLOCKED", NONE: "DRAFT" }[campaign.message_status] || "DRAFT";
  const risk = data.risk_list;
  const facts = campaign.fact_package || {};

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E3E8EF] bg-white px-4 py-3 shadow-sm">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{T(isID, "Sesi aktif", "Active session")}</p>
          <p className="font-semibold text-[#102A43]">{campaign.name} <span className="ml-1 font-mono text-xs text-[#8290A1]">{campaign.campaign_id}</span></p>
        </div>
        <span className="flex items-center gap-2">
          <StatusBadge value={campaign.status} />
          <button type="button" onClick={refresh} className="rounded-md border border-[#DCE3EC] px-3 py-1.5 text-xs font-semibold text-[#52677F]">{T(isID, "Muat ulang", "Refresh")}</button>
          <button type="button" onClick={onReset} className="rounded-md border border-[#1455A0] px-3 py-1.5 text-xs font-semibold text-[#1455A0]">{T(isID, "Sesi baru", "New session")}</button>
        </span>
      </div>
      <Stepper isID={isID} doneUpTo={doneUpTo} current={current} />

      <Section step="RISK_LIST" index={1} isID={isID} status={<StatusBadge value="ALLOWED" label={T(isID, "Dari CRM", "From CRM")} />}>
        {risk ? (
          <div className="grid gap-3 md:grid-cols-4">
            <MetricCard label={T(isID, "Daftar", "List")} value={formatCount(risk.customers)} note={`${risk.name} · ${risk.list_id}`} />
            <MetricCard label={T(isID, "Dikirim oleh", "Sent by")} value={String(risk.created_by_role).toUpperCase()} note={when(risk.created_at)} />
            <MetricCard label={T(isID, "Kriteria", "Criteria")} value={risk.criteria?.top_n ? `Top ${risk.criteria.top_n}` : T(isID, "Pilihan manual", "Manual pick")}
              note={risk.criteria?.min_churn_prob != null ? `churn ≥ ${formatPercent(risk.criteria.min_churn_prob)}${risk.criteria.lifecycle_status ? ` · ${risk.criteria.lifecycle_status}` : ""}` : ""} />
            <MetricCard label="Status" value={risk.status} note={risk.note || ""} />
          </div>
        ) : <p className="text-sm text-[#718198]">{T(isID, "Campaign ini tidak berasal dari daftar CRM.", "This campaign did not start from a CRM list.")}</p>}
      </Section>

      <Section step="CAMPAIGN" index={2} isID={isID} status={<StatusBadge value="ALLOWED" label={T(isID, "Dibuat", "Created")} />}>
        <div className="grid gap-2 text-sm text-[#52677F] md:grid-cols-2">
          <p><strong>{T(isID, "Tujuan", "Objective")}:</strong> {campaign.objective}</p>
          <p><strong>{T(isID, "Channel utama", "Preferred channel")}:</strong> {campaign.target?.preferred_channel || "—"}</p>
          <p><strong>{T(isID, "Penawaran", "Offer")}:</strong> {facts.offer_item_id ? `${facts.offer_item_id} · ` : ""}{facts.offer_name || campaign.offer || "—"}{facts.offer_item_id ? T(isID, " (katalog Product)", " (Product catalogue)") : (facts.offer_name ? T(isID, " (teks bebas, di luar katalog)", " (free text, not in catalogue)") : "")}{facts.discount_pct != null ? ` · ${facts.discount_pct}%` : ""}{facts.valid_days ? ` · ${facts.valid_days} ${T(isID, "hari", "days")}` : ""}</p>
          <p><strong>{T(isID, "Control", "Control")}:</strong> {Math.round(campaign.control_share * 100)}% · seed {campaign.random_seed}</p>
          <p><strong>{T(isID, "Jendela ukur", "Measurement window")}:</strong> {campaign.measurement_start || T(isID, "mulai saat launch", "starts at launch")} → {campaign.measurement_end || "+30d"}</p>
          <p><strong>{T(isID, "Dibuat", "Created")}:</strong> {when(campaign.created_at)} · {String(campaign.created_by_role).toUpperCase()}</p>
        </div>
      </Section>

      <Section step="AUDIENCE" index={3} isID={isID} status={<StatusBadge value="ALLOWED" label={data.eligibility ? `${formatCount(data.eligibility.eligible)} ${T(isID, "lolos", "eligible")}` : "—"} />}>
        <AudienceSection isID={isID} journey={data} />
      </Section>

      <Section step="MESSAGE" index={4} isID={isID} status={<StatusBadge value={msgBadge} label={campaign.message_status} />}
        action={<Sparkles size={16} className="text-[#5B3FD1]" />}>
        <p className="text-sm text-[#52677F]">{T(isID,
          "Draf dibuat oleh generator template dari fact package (tanpa LLM eksternal) dan tidak pernah terkirim otomatis. Setujui atau tolak dengan catatan; setiap versi tersimpan.",
          "The draft comes from a template generator over the fact package (no external LLM) and is never sent automatically. Approve or reject with a note; every version is kept.")}</p>
        <MessageStep key={`${campaign.campaign_id}:${campaign.message_status}:${campaign.updated_at}`} isID={isID} campaign={campaign} onChanged={refresh} canEdit />
      </Section>

      <Section step="EXPOSURE" index={5} isID={isID} status={<StatusBadge value={campaign.status} />} action={<ShieldCheck size={16} className="text-[#1455A0]" />}>
        <ExposureSection key={`${campaign.status}:${campaign.updated_at}`} isID={isID} journey={data} onChanged={refresh} />
      </Section>

      <Section step="RESULTS" index={6} isID={isID} status={data.results ? <StatusBadge value={data.results.mode} /> : <StatusBadge value="DRAFT" label={T(isID, "Menunggu launch", "Waiting for launch")} />}>
        <ResultsSection isID={isID} journey={data} />
      </Section>

      <Section step="AUDIT" index={7} isID={isID} status={<StatusBadge value="ALLOWED" label={`${(data.trail || []).length} ${T(isID, "kejadian", "events")}`} />}>
        <AuditSection isID={isID} journey={data} onNavigate={onNavigate} />
      </Section>
    </>
  );
}

export default function RetentionJourney({ language = "English", onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const [campaignId, setCampaignId] = useState(readStoredJourney);
  const choose = (id) => {
    storeJourney(id);
    setCampaignId(id);
    window.scrollTo?.({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="MARKETING · SESI RETENSI"
        title={T(isID, "Sesi Retensi End-to-End", "End-to-End Retention Journey")}
        description={{
          id: "Satu sesi utuh: pelanggan berisiko dari CRM → campaign → saring consent, frekuensi & komplain → draf pesan AI disetujui/ditolak → treatment vs control → konversi & revenue inkremental → audit trail.",
          en: "One complete session: at-risk customers from CRM → campaign → consent, frequency & complaint filter → AI draft approved/rejected → treatment vs control → conversion & incremental revenue → audit trail.",
        }}
      />
      {campaignId
        ? <JourneyView key={campaignId} isID={isID} campaignId={campaignId} onReset={() => choose(null)} onNavigate={onNavigate} />
        : <StartSession isID={isID} onChoose={choose} onNavigate={onNavigate} />}
    </div>
  );
}
