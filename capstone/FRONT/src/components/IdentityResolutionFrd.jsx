import { useState } from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, Circle, Fingerprint, Search, ShieldCheck } from "lucide-react";
import { ApiState } from "./ApiData";
import ModuleIntro from "./ModuleIntro";
import useApi from "../hooks/useApi";
import { getApiResponse, postApi } from "../services/api";
import { newRequestId } from "../data/workflowOptions";
import { formatCount } from "../utils/format";

const PAGE_SIZE = 5;
const ATTR = {
  phone: { id: "No. HP", en: "Phone" },
  email: { id: "Email", en: "Email" },
  name: { id: "Nama", en: "Name" },
};
const STATUS = {
  PENDING: { id: "Menunggu review", en: "Pending review", cls: "bg-[#FFF3E8] text-[#B45309]" },
  NEEDS_MORE_EVIDENCE: { id: "Perlu bukti tambahan", en: "Needs more evidence", cls: "bg-[#FEF7E0] text-[#8A6100]" },
  MANUALLY_LINKED: { id: "Digabung (orang sama)", en: "Linked (same person)", cls: "bg-[#E8F5EF] text-[#16805D]" },
  MANUALLY_SEPARATED: { id: "Dipisah (orang berbeda)", en: "Separated (different person)", cls: "bg-[#EAF3FC] text-[#1455A0]" },
};
const DECISION_LABEL = {
  SAME_PERSON: { id: "Orang yang sama", en: "Same person" },
  DIFFERENT_PERSON: { id: "Orang berbeda", en: "Different person" },
  NEEDS_MORE_EVIDENCE: { id: "Perlu bukti tambahan", en: "Needs more evidence" },
};

const t = (isID, pair) => (isID ? pair.id : pair.en);

function Metric({ label, value, note }) {
  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-[#102A43]">{value}</p>
      {note && <p className="mt-1 text-xs leading-5 text-[#8290A1]">{note}</p>}
    </article>
  );
}

function RuleCard({ rule, isID }) {
  const weights = rule.weights || {};
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h2 className="font-semibold text-[#102A43]">{isID ? "Aturan pencocokan" : "Matching rule"}</h2>
      <div className="mt-3 grid gap-5 lg:grid-cols-2">
        <div className="space-y-2">
          {Object.entries(weights).map(([attr, w]) => (
            <div key={attr} className="flex items-center gap-3 text-sm">
              <span className="w-16 text-[#52677F]">{t(isID, ATTR[attr])}</span>
              <div className="h-2.5 flex-1 rounded-full bg-[#EEF2F7]">
                <div className="h-2.5 rounded-full bg-[#1976C9]" style={{ width: `${w * 100}%` }} />
              </div>
              <span className="w-10 text-right font-semibold text-[#102A43]">{w.toFixed(2)}</span>
            </div>
          ))}
          <p className="pt-1 text-xs leading-5 text-[#718198]">
            {isID
              ? "Skor = bobot atribut yang cocok ÷ bobot atribut yang tersedia di kedua record. Nama dinilai dengan kemiripan teks."
              : "Score = weight of matching attributes ÷ weight of attributes present in both records. Names use text similarity."}
          </p>
        </div>
        <div className="space-y-2 text-sm">
          <div className="flex gap-2"><span className="rounded bg-[#E8F5EF] px-2 py-0.5 font-semibold text-[#16805D]">≥ {Number(rule.auto_link_threshold).toFixed(2)}</span><span className="text-[#52677F]">{isID ? "ditautkan otomatis" : "linked automatically"}</span></div>
          <div className="flex gap-2"><span className="rounded bg-[#FFF3E8] px-2 py-0.5 font-semibold text-[#B45309]">{Number(rule.review_threshold).toFixed(2)} – &lt;{Number(rule.auto_link_threshold).toFixed(2)}</span><span className="text-[#52677F]">{isID ? "ditinjau manual oleh CRM (tidak pernah digabung otomatis)" : "manual CRM review (never merged automatically)"}</span></div>
          <div className="flex gap-2"><span className="rounded bg-[#EEF2F7] px-2 py-0.5 font-semibold text-[#52677F]">&lt; {Number(rule.review_threshold).toFixed(2)}</span><span className="text-[#52677F]">{isID ? "identitas baru" : "new identity"}</span></div>
          <ul className="list-disc pl-5 pt-1 text-xs leading-5 text-[#718198]">
            {(rule.normalization || []).map((n) => <li key={n}>{n}</li>)}
            {rule.blocking && <li>{rule.blocking}</li>}
          </ul>
        </div>
      </div>
    </section>
  );
}

function LinkTable({ links, isID }) {
  const systems = [...new Set(links.map((l) => l.source_system))];
  const cell = (system, status) =>
    links.filter((l) => l.source_system === system && l.identity_status === status).reduce((s, l) => s + l.records, 0);
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h2 className="font-semibold text-[#102A43]">{isID ? "Hasil penautan per sistem sumber" : "Linking result by source system"}</h2>
      <table className="mt-3 w-full text-left text-sm">
        <thead className="text-xs uppercase text-[#5A6B80]">
          <tr><th className="py-2">{isID ? "Sistem" : "System"}</th><th>{isID ? "Tertaut" : "Linked"}</th><th>{isID ? "Ditinjau" : "In review"}</th><th>{isID ? "Identitas baru" : "New identity"}</th></tr>
        </thead>
        <tbody>
          {systems.map((s) => (
            <tr key={s} className="border-t border-[#E3E8EF]">
              <td className="py-2 font-semibold">{s}</td>
              <td>{formatCount(cell(s, "LINKED"))}</td>
              <td>{formatCount(cell(s, "REVIEW_NEEDED"))}</td>
              <td>{formatCount(cell(s, "NEW"))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Field({ label, value, mono }) {
  return (
    <div className="flex gap-2 text-sm">
      <span className="w-24 shrink-0 text-[#718198]">{label}</span>
      <span className={`min-w-0 break-words text-[#172033] ${mono ? "font-mono text-xs" : ""}`}>{value ?? "—"}</span>
    </div>
  );
}

function ReviewCard({ item, isID, onDone }) {
  const [decision, setDecision] = useState("");
  const [reason, setReason] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const status = STATUS[item.review_status] || STATUS.PENDING;
  const decided = item.review_status === "MANUALLY_LINKED" || item.review_status === "MANUALLY_SEPARATED";
  const isCrmPair = item.source_system === "CRM";

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const result = await postApi(`/api/crm/identity-resolution/frd/${item.review_id}/decision`, {
        request_id: newRequestId(),
        decision,
        reason: reason.trim(),
        reviewer_name: reviewer.trim() || null,
      });
      setMessage({ ok: true, text: result.message });
      setReason("");
      setDecision("");
      onDone();
    } catch (error) {
      setMessage({ ok: false, text: error.message });
    } finally {
      setBusy(false);
    }
  }

  const options = [
    {
      value: "SAME_PERSON",
      note: isCrmPair
        ? isID ? "Kedua pelanggan CRM digabung menjadi satu Golden ID." : "Both CRM customers share one Golden ID."
        : isID ? `Record ikut Golden ID ${item.candidate_golden_id}.` : `Record joins Golden ID ${item.candidate_golden_id}.`,
    },
    {
      value: "DIFFERENT_PERSON",
      note: isCrmPair
        ? isID ? "Masing-masing pelanggan mendapat Golden ID sendiri." : "Each customer keeps its own Golden ID."
        : isID ? "Record menjadi identitas baru (Golden ID baru)." : "Record becomes a new identity (new Golden ID).",
    },
    { value: "NEEDS_MORE_EVIDENCE", note: isID ? "Tetap di antrean, tidak ada perubahan." : "Stays in the queue, nothing changes." },
  ];

  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-[#102A43]">
            {item.review_id} · {isCrmPair ? (isID ? "CRM vs CRM" : "CRM vs CRM") : `${item.source_system} → CRM`}
          </p>
          <p className="mt-0.5 text-xs text-[#718198]">
            {isID ? "Skor" : "Score"} <b>{item.match_score}</b> · {item.match_reason} · {item.created_at}
          </p>
        </div>
        <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${status.cls}`}>{t(isID, status)}</span>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div className="space-y-1.5 rounded-lg border border-[#E3E8EF] bg-[#FAFBFD] p-3">
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
            {isCrmPair ? (isID ? "Pelanggan CRM yang ditinjau" : "CRM customer under review") : (isID ? "Record yang dicocokkan" : "Record being matched")}
          </p>
          <Field label="ID" value={`${item.source_system} · ${item.source_record_id}`} mono />
          {item.record_provisional_id && <Field label={isID ? "ID sementara" : "Provisional ID"} value={item.record_provisional_id} mono />}
          <Field label={t(isID, ATTR.name)} value={item.record_name} />
          <Field label={t(isID, ATTR.phone)} value={item.record_phone} />
          <Field label={t(isID, ATTR.email)} value={item.record_email} />
          {item.record_registered_at && <Field label={isID ? "Terdaftar" : "Registered"} value={String(item.record_registered_at)} />}
        </div>
        <div className="space-y-1.5 rounded-lg border border-[#E3E8EF] bg-[#FAFBFD] p-3">
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">{isID ? "Kandidat pelanggan CRM" : "Candidate CRM customer"}</p>
          <Field label="ID" value={`${item.candidate_customer_id} · ${item.candidate_golden_id ?? "—"}`} mono />
          <Field label={t(isID, ATTR.name)} value={item.candidate_name} />
          <Field label={t(isID, ATTR.phone)} value={item.candidate_phone} />
          <Field label={t(isID, ATTR.email)} value={item.candidate_email} />
          <Field label={isID ? "Kota / daftar" : "City / joined"} value={`${item.candidate_city ?? "—"} · ${item.candidate_registered_at ?? "—"}`} />
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        {(item.comparison?.attributes || []).map((a) => (
          <span
            key={a.attribute}
            className={`rounded-full px-2.5 py-1 font-semibold ${a.match === true ? "bg-[#E8F5EF] text-[#16805D]" : a.match === false ? "bg-[#FDECEC] text-[#B42318]" : "bg-[#EEF2F7] text-[#718198]"}`}
          >
            {t(isID, ATTR[a.attribute])} {a.match === true ? "✓" : a.match === false ? "✗" : "—"}
            {a.attribute === "name" && a.similarity != null ? ` (${Math.round(a.similarity * 100)}%)` : ""} · {isID ? "bobot" : "weight"} {a.weight}
          </span>
        ))}
        <span className="rounded-full bg-[#EAF3FC] px-2.5 py-1 font-semibold text-[#1455A0]">
          {isID ? "Skor dihitung ulang" : "Recomputed score"} {item.comparison?.score}
        </span>
      </div>

      {decided && (
        <div className="mt-4 rounded-lg border border-[#CDEBDD] bg-[#F3FBF7] p-3 text-sm text-[#215C45]">
          <p className="font-semibold">{isID ? "Hasil keputusan" : "Decision result"}</p>
          <ul className="mt-1 space-y-0.5">
            {item.resulting_links.map((l) => (
              <li key={`${l.source_system}-${l.record_id}`} className="font-mono text-xs">{l.source_system} {l.record_id} → {l.golden_customer_id}</li>
            ))}
          </ul>
        </div>
      )}
      {item.history?.length > 0 && (
        <div className="mt-3 text-xs text-[#52677F]">
          <p className="font-semibold uppercase tracking-wide text-[#5A6B80]">{isID ? "Riwayat review (audit)" : "Review history (audit)"}</p>
          <ul className="mt-1 space-y-1">
            {item.history.map((h) => (
              <li key={h.decision_id}>
                {h.created_at?.slice(0, 19).replace("T", " ")} · <b>{t(isID, DECISION_LABEL[h.decision])}</b> · {h.reviewer_name || h.reviewer_role} — {h.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      <form onSubmit={submit} className="mt-4 space-y-3 border-t border-[#E3E8EF] pt-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
          {decided ? (isID ? "Ubah keputusan (tercatat sebagai riwayat baru)" : "Change decision (recorded as new history)") : (isID ? "Keputusan reviewer" : "Reviewer decision")}
        </p>
        <div className="grid gap-2 md:grid-cols-3">
          {options.map((o) => (
            <label key={o.value} className={`cursor-pointer rounded-lg border p-3 text-sm ${decision === o.value ? "border-[#1976C9] bg-[#EAF3FC]" : "border-[#DCE3EC]"}`}>
              <input type="radio" name={`d-${item.review_id}`} value={o.value} checked={decision === o.value} onChange={() => setDecision(o.value)} className="mr-2" />
              <b>{t(isID, DECISION_LABEL[o.value])}</b>
              <span className="mt-1 block text-xs text-[#718198]">{o.note}</span>
            </label>
          ))}
        </div>
        <div className="grid gap-2 md:grid-cols-[1fr_220px]">
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            minLength={10}
            maxLength={1000}
            placeholder={isID ? "Alasan / bukti (min. 10 karakter), mis. HP sama tetapi nama & email berbeda, alamat beda kota" : "Reason / evidence (min. 10 characters)"}
            className="min-h-16 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm"
          />
          <input
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            maxLength={80}
            placeholder={isID ? "Nama reviewer (opsional)" : "Reviewer name (optional)"}
            className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm"
          />
        </div>
        <button
          type="submit"
          disabled={busy || !decision || reason.trim().length < 10}
          className="rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
        >
          {busy ? (isID ? "Menyimpan..." : "Saving...") : isID ? "Simpan keputusan" : "Save decision"}
        </button>
        {message && <p role="status" className={`text-sm ${message.ok ? "text-[#16805D]" : "text-[#B42318]"}`}>{message.text}</p>}
      </form>
    </article>
  );
}

function GoldenLookup({ isID, refreshKey }) {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function lookup(event) {
    event?.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError("");
    try {
      const payload = await getApiResponse(`/api/crm/identity-resolution/frd/golden/${encodeURIComponent(query.trim())}`, {});
      setResult(payload.data);
    } catch (e) {
      setResult(null);
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm" data-refresh={refreshKey}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Fingerprint size={19} className="text-[#1455A0]" />
          <h2 className="font-semibold text-[#102A43]">{isID ? "Cek Golden Customer ID" : "Look up a Golden Customer ID"}</h2>
        </div>
        <form onSubmit={lookup} className="flex gap-2">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="GLD00001 / CUST00001 / POS000001" className="w-64 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
          <button type="submit" disabled={loading} className="flex items-center gap-1 rounded-md bg-[#1455A0] px-3 py-2 text-sm font-semibold text-white disabled:opacity-40"><Search size={14} />{isID ? "Cari" : "Search"}</button>
        </form>
      </div>
      {error && <p className="mt-3 text-sm text-[#B42318]">{error}</p>}
      {result && (
        <div className="mt-4">
          <p className="text-sm text-[#52677F]">
            <span className="font-mono font-semibold text-[#173D68]">{result.golden_customer_id}</span> · {result.profile?.full_name ?? "—"} · {result.profile?.identity_status}
            {result.manual_reviews?.length > 0 && <> · {isID ? "diputuskan lewat" : "decided via"} {result.manual_reviews.join(", ")}</>}
          </p>
          <table className="mt-3 w-full text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs uppercase text-[#5A6B80]">
              <tr><th className="px-3 py-2">{isID ? "Sistem" : "System"}</th><th>Record</th><th>{isID ? "Nama" : "Name"}</th><th>{isID ? "Metode" : "Method"}</th><th>Conf.</th><th>{isID ? "Asal tautan" : "Link origin"}</th></tr>
            </thead>
            <tbody>
              {result.linked_records.map((r) => (
                <tr key={`${r.source_system}-${r.source_record_id}`} className="border-t border-[#E3E8EF]">
                  <td className="px-3 py-2">{r.source_system}</td>
                  <td className="font-mono text-xs">{r.source_record_id}</td>
                  <td>{r.name}</td>
                  <td>{r.match_method}</td>
                  <td>{r.match_confidence}</td>
                  <td className="text-xs">{r.link_origin === "PIPELINE" ? (isID ? "Otomatis" : "Automatic") : r.link_origin}</td>
                </tr>
              ))}
              {!result.linked_records.length && (
                <tr><td colSpan={6} className="px-3 py-4 text-center text-[#8290A1]">{isID ? "Belum ada record yang tertaut (masih menunggu review)." : "No linked records yet (still in review)."}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function IdentityResolutionFrd({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [status, setStatus] = useState("OPEN");
  const [system, setSystem] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const data = useApi("/api/crm/identity-resolution/frd", {
    status, source_system: system || undefined, search: search || undefined, limit: PAGE_SIZE, offset,
  });
  const d = data.data || {};
  const s = d.summary || {};
  const q = d.queue_counts || {};
  const open = (q.PENDING || 0) + (q.NEEDS_MORE_EVIDENCE || 0);

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="CRM · IDENTITY RESOLUTION"
        title={isID ? "Resolusi Identitas" : "Identity Resolution"}
        description={{
          id: "Record CRM, POS, APP, dan ECOM disatukan menjadi Golden Customer ID; kecocokan yang ragu ditinjau manual oleh CRM dan setiap keputusan tercatat di audit.",
          en: "CRM, POS, APP and ECOM records are unified into Golden Customer IDs; uncertain matches are reviewed manually by CRM and every decision is audited.",
        }}
      />
      <ApiState loading={data.loading && !data.data} error={data.error} retry={data.retry} language={language} />

      {data.data && (
        <>
          <div className={`flex items-center gap-3 rounded-xl border p-4 text-sm ${d.frd_manual_review_done ? "border-[#CDEBDD] bg-[#F3FBF7] text-[#215C45]" : "border-[#F1D6A8] bg-[#FFF8EF] text-[#87521A]"}`}>
            {d.frd_manual_review_done ? <CheckCircle2 size={20} /> : <Circle size={20} />}
            <span>
              <b>{isID ? "Kriteria FRD: minimal satu kasus ditinjau manual" : "FRD criterion: at least one manually reviewed case"}</b>
              {" — "}
              {d.frd_manual_review_done
                ? isID ? `terpenuhi (${q.decided} kasus sudah diputuskan).` : `met (${q.decided} case(s) decided).`
                : isID ? "belum. Pilih satu kasus di antrean di bawah dan simpan keputusan." : "not yet. Pick a case in the queue below and save a decision."}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Metric label={isID ? "Pelanggan CRM" : "CRM customers"} value={formatCount(s.crm_customers)} note={isID ? `${formatCount(s.source_records)} record POS/APP/ECOM` : `${formatCount(s.source_records)} POS/APP/ECOM records`} />
            <Metric label="Golden Customer ID" value={formatCount(s.golden_profiles)} note={`${formatCount(s.golden_resolved)} resolved · ${formatCount(s.golden_new)} ${isID ? "baru" : "new"} · ${formatCount(s.golden_provisional)} ${isID ? "sementara" : "provisional"}`} />
            <Metric label={isID ? "Tertaut otomatis" : "Linked automatically"} value={formatCount(s.auto_linked_records)} note={isID ? "Record sumber dengan skor ≥ 0,92" : "Source records scoring ≥ 0.92"} />
            <Metric label={isID ? "Antrean review" : "Review queue"} value={formatCount(open)} note={`${formatCount(q.decided)} ${isID ? "sudah diputuskan manual" : "decided manually"} · ${formatCount(q.total)} total`} />
          </div>

          <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
            {d.rule && <RuleCard rule={d.rule} isID={isID} />}
            <LinkTable links={d.links || []} isID={isID} />
          </div>

          {d.contact_masked && (
            <section className="flex items-start gap-3 rounded-xl border border-[#D5E5F4] bg-[#F8FBFF] p-4 text-sm text-[#36506B]">
              <ShieldCheck size={18} className="mt-0.5 shrink-0 text-[#1455A0]" />
              {isID
                ? "Mode demo publik: HP dan email disamarkan. Tanda ✓/✗ tetap dihitung dari nilai aslinya."
                : "Public demo: phone and email are masked. The ✓/✗ badges are computed from the real values."}
            </section>
          )}

          <section className="space-y-4">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-[#102A43]">{isID ? "Antrean review manual" : "Manual review queue"}</h2>
                <p className="mt-1 text-sm text-[#718198]">
                  {isID ? "Skor 0,60–0,92 tidak pernah digabung otomatis. Keputusan disimpan di audit; data sumber di DuckDB tidak diubah." : "Scores of 0.60–0.92 are never merged automatically. Decisions go to the audit log; DuckDB source data is not changed."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {[["OPEN", isID ? `Terbuka (${open})` : `Open (${open})`], ["DECIDED", isID ? `Diputuskan (${q.decided || 0})` : `Decided (${q.decided || 0})`], ["ALL", isID ? "Semua" : "All"]].map(([v, l]) => (
                  <button key={v} type="button" onClick={() => { setStatus(v); setOffset(0); }} className={`rounded-md px-3 py-2 text-sm font-semibold ${status === v ? "bg-[#1455A0] text-white" : "border border-[#DCE3EC] bg-white text-[#36506B]"}`}>{l}</button>
                ))}
                <select value={system} onChange={(e) => { setSystem(e.target.value); setOffset(0); }} className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2 text-sm">
                  <option value="">{isID ? "Semua sistem" : "All systems"}</option>
                  {Object.entries(d.queue_by_system || {}).map(([k, v]) => <option key={k} value={k}>{k} ({v})</option>)}
                </select>
                <input type="search" value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0); }} placeholder={isID ? "Cari REV / CUST / nama" : "Search REV / CUST / name"} className="w-48 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
              </div>
            </div>
            {(d.items || []).map((item) => <ReviewCard key={item.review_id} item={item} isID={isID} onDone={data.retry} />)}
            {!data.loading && !(d.items || []).length && (
              <p className="rounded-lg border border-dashed border-[#DCE3EC] bg-white px-4 py-6 text-center text-sm text-[#8290A1]">{isID ? "Tidak ada kasus untuk filter ini." : "No cases for this filter."}</p>
            )}
            <div className="flex items-center justify-between text-xs text-[#718198]">
              <span>{formatCount(d.total)} {isID ? "kasus" : "cases"} · {offset + 1}–{Math.min(offset + PAGE_SIZE, d.total || 0)}</span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0 || data.loading} onClick={() => setOffset((v) => Math.max(0, v - PAGE_SIZE))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="prev"><ArrowLeft size={15} /></button>
                <button type="button" disabled={offset + PAGE_SIZE >= (d.total || 0) || data.loading} onClick={() => setOffset((v) => v + PAGE_SIZE)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="next"><ArrowRight size={15} /></button>
              </div>
            </div>
          </section>

          <GoldenLookup isID={isID} refreshKey={q.decided} />
        </>
      )}
    </div>
  );
}
