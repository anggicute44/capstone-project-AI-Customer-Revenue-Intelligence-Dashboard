import { useState } from "react";
import { ArrowLeft, ArrowRight, ChevronRight } from "lucide-react";
import { ApiChart, ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice, SelectField, StatusBadge } from "../components/WorkflowUi";
import { RiskHandoffCard } from "../components/RiskFlow";
import useApi from "../hooks/useApi";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";

const LIFECYCLES = ["Active Customers", "Loyal Customers", "At Risk Customers", "Dormant Customers", "New Customers", "Reactivated Customers"];
const TIERS = ["Platinum", "Gold", "Silver", "Bronze"];
const VALIDITY = ["Aktif", "Hampir habis", "Kedaluwarsa"];
const BANDS = ["VERY_HIGH", "HIGH", "MEDIUM", "LOW"];
const PAGE = 15;

const T = (isID, id, en) => (isID ? id : en);
const short = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  if (Math.abs(n) >= 1e12) return `Rp ${(n / 1e12).toFixed(1)} T`;
  if (Math.abs(n) >= 1e9) return `Rp ${(n / 1e9).toFixed(1)} M`;
  if (Math.abs(n) >= 1e6) return `Rp ${(n / 1e6).toFixed(1)} jt`;
  return formatCurrency(n);
};

function Card({ title, children, action }) {
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-[#102A43]">{title}</h2>
        {action}
      </div>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Table({ columns, rows, onRow }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-left text-sm">
        <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
          <tr>{columns.map((c) => <th key={c.label} className="px-3 py-2.5">{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={row.customer_id || row.ticket_id || i} onClick={onRow ? () => onRow(row) : undefined} className={`border-t border-[#E3E8EF] ${onRow ? "cursor-pointer hover:bg-[#F7FAFE]" : ""}`}>
              {columns.map((c) => <td key={c.label} className="px-3 py-2.5">{c.render ? c.render(row) : row[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function usePayload(path) {
  const request = useApi(path);
  return { ...request, payload: request.data || {} };
}

function Missing({ isID }) {
  return (
    <Notice tone="warn">
      {T(isID, "Data tim (lifecycle, CLV tier, propensity) belum masuk ke database. Restart backend dengan STOP_VTEKI.bat lalu START_VTEKI.bat; data diimpor otomatis.",
        "Team data (lifecycle, CLV tier, propensity) is not in the database yet. Restart the backend; it is imported automatically.")}
    </Notice>
  );
}

export function CustomerList({ isID, title, defaults = {}, sort = "clv", show = [], onOpenCustomer, extraParams = {} }) {
  const [filters, setFilters] = useState({ lifecycle_status: "", clv_tier: "", membership_validity: "", churn_risk_band: "", search: "", ...defaults });
  const [offset, setOffset] = useState(0);
  const request = useApi("/api/insights/crm/customers", { ...filters, sort, limit: PAGE, offset, ...extraParams });
  const data = request.data || {};
  const set = (key) => (value) => { setFilters((f) => ({ ...f, [key]: value })); setOffset(0); };
  const all = T(isID, "Semua", "All");
  const columns = [
    { label: T(isID, "Pelanggan", "Customer"), render: (r) => (<div><p className="font-medium text-[#102A43]">{r.customer_name}</p><p className="font-mono text-xs text-[#8290A1]">{r.golden_customer_id} · {r.customer_id}</p></div>) },
    { label: "Lifecycle", key: "lifecycle_status" },
    { label: "CLV", render: (r) => (<div>{short(r.clv)}<p className="text-xs text-[#8290A1]">{r.clv_tier}</p></div>) },
    ...(show.includes("churn") ? [{ label: T(isID, "Risiko churn", "Churn risk"), render: (r) => (<div>{formatPercent(r.churn_prob)}<p className="text-xs text-[#8290A1]">{r.churn_risk_band}{!r.churn_risk_band || r.churn_prob == null ? "" : ["HIGH", "VERY_HIGH"].includes(r.churn_risk_band) ? T(isID, " · churn", " · churn") : T(isID, " · tidak churn", " · not churn")}</p></div>) }] : []),
    ...(show.includes("risk") ? [{ label: T(isID, "CLV berisiko", "CLV at risk"), render: (r) => short(r.clv_at_risk) }] : []),
    ...(show.includes("membership") ? [{ label: T(isID, "Berlaku sampai", "Valid until"), render: (r) => (<div>{r.membership_valid_until || "—"}<p className={`text-xs ${r.membership_days_left < 0 ? "text-[#B42318]" : "text-[#8290A1]"}`}>{r.membership_days_left == null ? "" : r.membership_days_left < 0 ? T(isID, `lewat ${-r.membership_days_left} hari`, `${-r.membership_days_left} days ago`) : T(isID, `sisa ${r.membership_days_left} hari`, `${r.membership_days_left} days left`)}</p></div>) }] : []),
    ...(show.includes("propensity") ? [{ label: T(isID, "Peluang beli produk 30 hari", "Product purchase 30d"), render: (r) => formatPercent(r.propensity_repeat_buy) }] : []),
    ...(show.includes("rfm") ? [{ label: "RFM", render: (r) => (<div>{r.rfm_code ?? "—"}<p className="text-xs text-[#8290A1]">skor {r.rfm_total_score ?? "—"}</p></div>) }] : []),
    { label: T(isID, "Aksi NBA", "NBA action"), render: (r) => (r.nba_action && r.nba_action !== "NO_ACTION" ? <span className="text-xs font-semibold text-[#1455A0]">{r.nba_action_detail || r.nba_action}<br /><span className="font-normal text-[#8290A1]">{r.nba_action_detail && r.nba_action_detail !== r.nba_action ? `${T(isID, "kelompok", "group")} ${r.nba_action} · ` : ""}{r.nba_channel}</span></span> : <span className="text-xs text-[#8290A1]">{T(isID, "Tidak ada", "None")}{r.nba_action_detail && r.nba_action_detail !== "NO_ACTION" ? ` (${r.nba_action_detail})` : ""}</span>) },
  ];
  return (
    <Card title={title}>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <SelectField label="Lifecycle" value={filters.lifecycle_status} onChange={set("lifecycle_status")} allLabel={all} options={LIFECYCLES} />
        <SelectField label="CLV tier" value={filters.clv_tier} onChange={set("clv_tier")} allLabel={all} options={TIERS} />
        {show.includes("churn") && <SelectField label={T(isID, "Risiko churn", "Churn risk")} value={filters.churn_risk_band} onChange={set("churn_risk_band")} allLabel={all} options={BANDS} />}
        {show.includes("membership") && <SelectField label="Membership" value={filters.membership_validity} onChange={set("membership_validity")} allLabel={all} options={VALIDITY} />}
        <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
          {T(isID, "Cari nama / ID", "Search name / ID")}
          <input value={filters.search} onChange={(e) => set("search")(e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2.5 text-sm font-normal" />
        </label>
      </div>
      <div className="mt-3">
        <ApiState loading={request.loading} error={request.error} retry={request.retry} empty={request.data && !(data.items || []).length} />
        {(data.items || []).length > 0 && <Table columns={columns} rows={data.items} onRow={onOpenCustomer ? (r) => onOpenCustomer(r.golden_customer_id) : undefined} />}
      </div>
      <div className="mt-3 flex items-center justify-between text-xs text-[#718198]">
        <span>{formatCount(data.total)} {T(isID, "pelanggan", "customers")}{onOpenCustomer ? T(isID, " · klik baris untuk membuka Customer 360", " · click a row to open Customer 360") : ""}</span>
        <div className="flex gap-2">
          <button type="button" disabled={offset === 0} onClick={() => setOffset((v) => Math.max(0, v - PAGE))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="prev"><ArrowLeft size={14} /></button>
          <button type="button" disabled={data.total == null || offset + PAGE >= data.total} onClick={() => setOffset((v) => v + PAGE)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="next"><ArrowRight size={14} /></button>
        </div>
      </div>
    </Card>
  );
}

export function FlowSteps({ isID, onNavigate, current, role = "CRM" }) {
  // CRM only picks at-risk customers; the rest of the session runs in Marketing.
  const marketingSteps = [
    { page: "Retention Journey", id: "Sesi retensi end-to-end", en: "End-to-end retention session" },
    { page: "Campaign Approval", id: "Semua campaign", en: "All campaigns" },
    { page: "Experiment Builder", id: "Treatment vs kontrol", en: "Treatment vs control" },
    { page: "Audit & Logs", id: "Audit trail", en: "Audit trail" },
  ];
  const steps = role === "Marketing" ? marketingSteps : [
    { page: "Churn Intelligence", id: "Pilih pelanggan berisiko → kirim ke Marketing", en: "Pick at-risk customers → send to Marketing" },
    { page: null, id: "Marketing: campaign, consent, pesan AI, treatment vs kontrol, hasil, audit", en: "Marketing: campaign, consent, AI message, treatment vs control, results, audit" },
  ];
  return (
    <nav className="flex flex-wrap items-center gap-1.5 rounded-xl border border-[#E3E8EF] bg-white p-2 text-sm shadow-sm" aria-label="workflow">
      {steps.map((step, i) => (
        <span key={step.page || step.en} className="flex items-center gap-1.5">
          {step.page ? (
            <button type="button" onClick={() => onNavigate?.(step.page)} className={`rounded-lg px-3 py-1.5 font-medium ${current === step.page ? "bg-[#1455A0] text-white" : "text-[#1E4E7E] hover:bg-[#EEF4FB]"}`}>
              {i + 1}. {isID ? step.id : step.en}
            </button>
          ) : (
            <span className="rounded-lg px-3 py-1.5 text-[#718198]">{i + 1}. {isID ? step.id : step.en}</span>
          )}
          {i < steps.length - 1 && <ChevronRight size={14} className="text-[#A0AEC0]" />}
        </span>
      ))}
    </nav>
  );
}

export function CrmOverviewPage({ language, onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/overview");
  const k = payload.kpi || {};
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · OVERVIEW" title={T(isID, "Ringkasan CRM", "CRM Overview")}
        description={{ id: `Kondisi pelanggan per ${payload.observation_cutoff || "tanggal data terakhir"} dan progres keputusan.`, en: `Customer state as of ${payload.observation_cutoff || "the latest data date"} and decision progress.` }} />
      <FlowSteps isID={isID} onNavigate={onNavigate} />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available === false && <Missing isID={isID} />}
      {payload.available && (
        <>
          <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
            <MetricCard tone="accent" label={T(isID, "Total pelanggan", "Customers")} value={formatCount(k.customers)} note={`CLV total ${short(k.total_clv)}`} />
            <MetricCard label={T(isID, "Membership aktif", "Active memberships")} value={formatCount(k.active_memberships)} note={`${formatCount(k.expiring_memberships)} ${T(isID, "hampir habis", "expiring")} · ${formatCount(k.expired_memberships)} ${T(isID, "kedaluwarsa", "expired")}`} />
            <MetricCard label="Revenue at risk" value={short(k.revenue_at_risk)} note={`${formatCount(k.predicted_churn)} ${T(isID, "pelanggan diprediksi churn (CLV × prob. churn)", "predicted churners (CLV × churn prob.)")}`} />
            <MetricCard label={T(isID, "Kandidat aksi NBA", "NBA candidates")} value={formatCount(k.nba_candidates)} note={`${formatCount(k.customers_with_open_complaints)} ${T(isID, "diblokir karena komplain terbuka", "blocked by open complaints")}`} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Pelanggan per lifecycle", "Customers by lifecycle")}>
              <ApiChart data={payload.lifecycle} categoryKey="segment" series={[{ key: "customers", name: T(isID, "Pelanggan", "Customers"), color: "#1455A0" }]} valueFormatter={formatCount} />
            </Card>
            <Card title={T(isID, "Total CLV per tier", "Total CLV by tier")}>
              <ApiChart data={payload.clv_tiers} categoryKey="tier" series={[{ key: "total_clv", name: "CLV", color: "#16805D" }]} valueFormatter={short} />
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

export function SegmentationPage({ language, onOpenCustomer, onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/segmentation");
  const matrix = {};
  (payload.rf_matrix || []).forEach((c) => { matrix[`${c.r_score}-${c.f_score}`] = c.customers; });
  const max = Math.max(1, ...(payload.rf_matrix || []).map((c) => c.customers));
  const tierRows = LIFECYCLES.map((seg) => {
    const row = { segment: seg };
    (payload.lifecycle_by_tier || []).filter((r) => r.segment === seg).forEach((r) => { row[r.tier] = r.customers; });
    return row;
  });
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · SEGMENTATION" title={T(isID, "Segmentasi Pelanggan", "Customer Segmentation")}
        description={{ id: "Segmen bisnis = lifecycle pelanggan; segmen RFM dari pipeline rfm.py (rfm_rules.json): skor kuintil R, F, M lalu aturan segmen (Champions, Loyal, At Risk, ...).", en: "Business segment = customer lifecycle; RFM segment from the rfm.py pipeline (rfm_rules.json): R, F, M quintile scores, then segment rules (Champions, Loyal, At Risk, ...)." }} />
      <FlowSteps isID={isID} onNavigate={onNavigate} current="Customer Segmentation" />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available === false && <Missing isID={isID} />}
      {payload.available && (
        <>
          <Card title={T(isID, "Profil tiap segmen lifecycle", "Lifecycle segment profile")}>
            <Table rows={payload.lifecycle} columns={[
              { label: "Segmen", key: "segment" },
              { label: T(isID, "Pelanggan", "Customers"), render: (r) => `${formatCount(r.customers)} (${formatPercent(r.share)})` },
              { label: T(isID, "Rata-rata belanja", "Avg spend"), render: (r) => short(r.avg_spend) },
              { label: T(isID, "Transaksi", "Transactions"), render: (r) => Number(r.avg_transactions || 0).toFixed(1) },
              { label: T(isID, "Hari sejak beli", "Days since purchase"), render: (r) => Math.round(r.avg_recency_days ?? 0) },
              { label: "CLV", render: (r) => short(r.avg_clv) },
              { label: T(isID, "Prob. churn", "Churn prob."), render: (r) => (r.avg_churn_prob == null
                ? <span className="text-[#718198]">{T(isID, "Tidak diskor (> 180 hari)", "Not scored (> 180 days)")}</span>
                : formatPercent(r.avg_churn_prob)) },
              { label: T(isID, "Rata-rata skor RFM", "Avg RFM score"), render: (r) => (r.avg_rfm_score == null
                ? <span className="text-[#718198]">{T(isID, "Tidak diskor (baru)", "Not scored (new)")}</span>
                : Number(r.avg_rfm_score).toFixed(1)) },
            ]} />
            <p className="mt-2 text-xs text-[#718198]">{T(isID,
              "Prob. churn hanya untuk pelanggan yang belanja dalam 180 hari terakhir (populasi model churn). Pelanggan Dormant/Lapsed sudah lewat batas itu, jadi tidak diprediksi; mereka ditangani lewat aksi reaktivasi, bukan retensi. Skor RFM tidak dihitung untuk pelanggan dengan transaksi pertama < 60 hari (masih New), jadi rata-ratanya dihitung dari pelanggan yang punya skor saja.",
              "Churn probability covers only customers who bought in the last 180 days (the churn model's population). Dormant/lapsed customers are past that line, so they get reactivation, not a churn score. RFM is not scored for customers whose first purchase is < 60 days old, so averages use scored customers only.")}</p>
            <p className="mt-2 text-xs text-[#718198]">{T(isID,
              "Skor RFM per pelanggan = R + F + M (3–15). R, F, dan M masing-masing nilai kuintil 1–5 dari pipeline rfm.py (rfm_rules.json): R = seberapa baru transaksi terakhir (paling baru = 5), F = jumlah transaksi, M = total belanja. Angka di tabel ini (mis. 8,6) adalah rata-rata skor itu untuk semua pelanggan di segmen tersebut.",
              "Customer RFM score = R + F + M (3–15); each is a 1–5 quintile from the team output (rfm_scores.csv): R = how recent, F = number of transactions, M = total spend. The table shows the segment average (e.g. 8.6).")}</p>
          </Card>
          <div className="rounded-xl border-2 border-[#BFD8F2] bg-[#F4F8FD] p-4 text-sm text-[#102A43]">
            <strong>{T(isID, "Langkah berikutnya:", "Next step:")}</strong>{" "}
            {T(isID, "segmen ini untuk memahami pelanggan. Untuk bertindak, buka Churn Intelligence → kotak \"Pelanggan berisiko → kirim ke Marketing\", centang pelanggan (atau ambil N teratas), lalu klik Kirim. Marketing yang membuat dan menjalankan kampanyenya.",
              "segments explain customers. To act, open Churn Intelligence → \"At-risk customers → send to Marketing\", tick customers (or take the top N) and click Send. Marketing builds and runs the campaign.")}
            <button type="button" onClick={() => onNavigate?.("Churn Intelligence")} className="ml-2 rounded-md bg-[#1455A0] px-3 py-1.5 text-xs font-semibold text-white">{T(isID, "Buka Churn Intelligence →", "Open Churn Intelligence →")}</button>
          </div>
          <Card title={T(isID, "Segmen RFM", "RFM segments")}>
            <Table rows={payload.rfm_segments || []} columns={[
              { label: T(isID, "Segmen", "Segment"), key: "segment" },
              { label: T(isID, "Pelanggan", "Customers"), render: (r) => `${formatCount(r.customers)} (${formatPercent(r.share)})` },
              { label: "CLV", render: (r) => short(r.avg_clv) },
              { label: T(isID, "Prob. churn", "Churn prob."), render: (r) => (r.avg_churn_prob == null ? "—" : formatPercent(r.avg_churn_prob)) },
              { label: T(isID, "Rata-rata skor RFM", "Avg RFM score"), render: (r) => (r.avg_rfm_score == null ? T(isID, "Tidak diskor", "Not scored") : Number(r.avg_rfm_score).toFixed(1)) },
            ]} />
            <p className="mt-2 text-xs text-[#718198]">{T(isID, "Not Scored = pelanggan baru (transaksi pertama < 60 hari) atau tanpa transaksi 12 bulan terakhir. Segmen sama dengan filter di Customers dan Audience Analytics Marketing.", "Not Scored = new customers (first purchase < 60 days ago) or no purchase in the last 12 months. Same segments as the Customers filter and Marketing Audience Analytics.")}</p>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Sebaran skor RFM (3–15)", "RFM score distribution (3–15)")}>
              <ApiChart data={payload.rfm_scores} categoryKey="score" series={[{ key: "customers", name: T(isID, "Pelanggan", "Customers"), color: "#1455A0" }]} valueFormatter={formatCount} />
            </Card>
            <Card title={T(isID, "Matriks Recency × Frequency", "Recency × Frequency matrix")}>
              <table className="w-full text-center text-xs">
                <thead><tr><th className="p-1 text-left text-[#5A6B80]">R \ F</th>{[1, 2, 3, 4, 5].map((f) => <th key={f} className="p-1 text-[#5A6B80]">F{f}</th>)}</tr></thead>
                <tbody>
                  {[5, 4, 3, 2, 1].map((r) => (
                    <tr key={r}>
                      <td className="p-1 text-left font-semibold text-[#5A6B80]">R{r}</td>
                      {[1, 2, 3, 4, 5].map((f) => {
                        const v = matrix[`${r}-${f}`] || 0;
                        return <td key={f} className="p-1"><div className="rounded py-2 font-semibold" style={{ background: `rgba(20,85,160,${0.08 + 0.8 * (v / max)})`, color: v / max > 0.5 ? "white" : "#102A43" }}>{formatCount(v)}</div></td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-[#718198]">{T(isID, "Kanan atas (R5·F5) = pelanggan terbaik; kiri bawah = perlu diaktifkan lagi.", "Top right (R5·F5) = best customers; bottom left = need reactivation.")}</p>
            </Card>
          </div>
          <Card title={T(isID, "Lifecycle × CLV tier", "Lifecycle × CLV tier")}>
            <Table rows={tierRows} columns={[{ label: "Segmen", key: "segment" }, ...TIERS.map((t) => ({ label: t, render: (r) => formatCount(r[t] || 0) }))]} />
          </Card>
          <CustomerList isID={isID} title={T(isID, "Daftar pelanggan per segmen", "Customers by segment")} show={["rfm", "churn"]} onOpenCustomer={onOpenCustomer} />
        </>
      )}
    </div>
  );
}

export function LifecyclePage({ language, onOpenCustomer, onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/segmentation");
  const rules = {
    "New Customers": T(isID, "Transaksi pertama < 60 hari lalu (atau belum bertransaksi)", "First purchase < 60 days ago (or no purchase yet)"),
    "Active Customers": T(isID, "Transaksi terakhir ≤ 90 hari lalu", "Last purchase ≤ 90 days ago"),
    "Loyal Customers": T(isID, "Aktif (≤ 90 hari) dan segmen RFM Champions/Loyal", "Active (≤ 90 days) and RFM segment Champions/Loyal"),
    "At Risk Customers": T(isID, "Transaksi terakhir 91–180 hari lalu", "Last purchase 91–180 days ago"),
    "Dormant Customers": T(isID, "Tidak bertransaksi > 180 hari", "No purchase for > 180 days"),
    "Reactivated Customers": T(isID, "Kembali belanja setelah jeda > 180 hari; transaksi kembali ≤ 90 hari lalu", "Came back after a gap > 180 days; return ≤ 90 days ago"),
  };
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · LIFECYCLE" title={T(isID, "Lifecycle Pelanggan", "Customer Lifecycle")}
        description={{ id: "Tahap lifecycle dari pipeline lifecycle.py (lifecycle_rules.json): dihitung dari hari sejak transaksi pertama, terakhir, dan jeda kembali. Sama dengan Marketing dan NBA.", en: "Lifecycle stage from the lifecycle.py pipeline (lifecycle_rules.json), based on days since first and last purchase and return gaps. Same as Marketing and NBA." }} />
      <FlowSteps isID={isID} onNavigate={onNavigate} />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available === false && <Missing isID={isID} />}
      {payload.available && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {(payload.lifecycle || []).map((s) => (
              <article key={s.segment} className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="font-semibold text-[#102A43]">{s.segment}</h3>
                  <span className="text-sm font-semibold text-[#1455A0]">{formatPercent(s.share)}</span>
                </div>
                <p className="mt-1 text-2xl font-semibold text-[#102A43]">{formatCount(s.customers)}</p>
                <p className="mt-1 text-xs text-[#718198]">{rules[s.segment]}</p>
                <div className="mt-3 grid grid-cols-3 gap-2 text-xs text-[#52677F]">
                  <span>CLV<br /><strong>{short(s.avg_clv)}</strong></span>
                  <span>{T(isID, "Churn", "Churn")}<br /><strong>{formatPercent(s.avg_churn_prob)}</strong></span>
                  <span>{T(isID, "Hari tanpa beli", "Days idle")}<br /><strong>{Math.round(s.avg_recency_days ?? 0)}</strong></span>
                </div>
              </article>
            ))}
          </div>
          <CustomerList isID={isID} title={T(isID, "Pelanggan per tahap", "Customers by stage")} defaults={{ lifecycle_status: "At Risk Customers" }} sort="churn" show={["churn", "membership"]} onOpenCustomer={onOpenCustomer} />
        </>
      )}
    </div>
  );
}

// Binary reading of the churn score (>= 0.5 = churn) next to the 4 bands, with the test-set
// accuracy / precision / recall / F1 and confusion matrix written by churn.py.
function ChurnClassificationCard({ isID, c }) {
  if (!c) return null;
  const t = c.test?.logistic_regression;
  const cm = t?.confusion_matrix || {};
  const pct = (v) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);
  return (
    <Card title={T(isID, "Prediksi biner: churn atau tidak (ambang 0,5)", "Binary prediction: churn or not (threshold 0.5)")}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <MetricCard tone="accent" label={T(isID, "Diprediksi CHURN (skor ≥ 0,5)", "Predicted CHURN (score ≥ 0.5)")} value={formatCount(c.predicted_churn)} note={T(isID, "= band Tinggi + Sangat tinggi", "= HIGH + VERY_HIGH bands")} />
        <MetricCard label={T(isID, "Diprediksi TIDAK churn (skor < 0,5)", "Predicted NOT churn (score < 0.5)")} value={formatCount(c.predicted_not_churn)} note={T(isID, "= band Rendah + Sedang", "= LOW + MEDIUM bands")} />
      </div>
      {t ? (
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">{T(isID, "Evaluasi pada data uji (snapshot 31 Mar 2026)", "Test-set evaluation (31 Mar 2026 snapshot)")}</p>
            <Table rows={[
              { m: "Accuracy", v: pct(t.accuracy), d: T(isID, "tebakan benar dari semua pelanggan", "correct out of all customers") },
              { m: "Precision", v: pct(t.precision), d: T(isID, "dari yang diprediksi churn, yang benar churn", "of predicted churners, truly churned") },
              { m: "Recall", v: pct(t.recall), d: T(isID, "dari yang benar churn, yang tertangkap model", "of true churners, caught by the model") },
              { m: "F1-score", v: pct(t.f1), d: T(isID, "rata-rata harmonis precision & recall", "harmonic mean of precision & recall") },
              { m: "ROC-AUC", v: c.roc_auc == null ? "—" : Number(c.roc_auc).toFixed(4), d: T(isID, "kemampuan mengurutkan, tanpa ambang", "ranking ability, threshold-free") },
            ]} columns={[{ label: T(isID, "Ukuran", "Metric"), key: "m" }, { label: T(isID, "Nilai", "Value"), key: "v" }, { label: T(isID, "Arti", "Meaning"), key: "d" }]} />
            {c.test.majority_class_accuracy != null && <p className="mt-2 text-xs text-[#718198]">{T(isID, `Pembanding: menebak kelas terbanyak untuk semua pelanggan = accuracy ${pct(c.test.majority_class_accuracy)}.`, `Baseline: always guessing the majority class = accuracy ${pct(c.test.majority_class_accuracy)}.`)}</p>}
          </div>
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">Confusion matrix</p>
            <table className="w-full text-sm">
              <thead><tr className="text-xs text-[#5A6B80]"><th></th><th className="py-2">{T(isID, "Prediksi: churn", "Predicted: churn")}</th><th>{T(isID, "Prediksi: tidak", "Predicted: not")}</th></tr></thead>
              <tbody>
                <tr className="border-t border-[#E3E8EF]"><td className="py-2 text-xs font-semibold text-[#5A6B80]">{T(isID, "Aktual: churn", "Actual: churn")}</td><td className="bg-[#E8F5EF] text-center font-semibold">{formatCount(cm.true_positive)}<br /><span className="text-xs font-normal">TP</span></td><td className="bg-[#FEF3F2] text-center">{formatCount(cm.false_negative)}<br /><span className="text-xs">FN</span></td></tr>
                <tr className="border-t border-[#E3E8EF]"><td className="py-2 text-xs font-semibold text-[#5A6B80]">{T(isID, "Aktual: tidak", "Actual: not")}</td><td className="bg-[#FEF3F2] text-center">{formatCount(cm.false_positive)}<br /><span className="text-xs">FP</span></td><td className="bg-[#E8F5EF] text-center font-semibold">{formatCount(cm.true_negative)}<br /><span className="text-xs font-normal">TN</span></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <Notice tone="info">{T(isID, "Angka evaluasi ambang 0,5 (accuracy, precision, recall, F1) muncul setelah PERBARUI_APLIKASI.bat dijalankan dengan churn.py terbaru.", "Threshold metrics appear after running PERBARUI_APLIKASI.bat with the latest churn.py.")}</Notice>
      )}
      <p className="mt-3 text-xs text-[#718198]">{c.rule}</p>
    </Card>
  );
}

export function ChurnPage({ language, onOpenCustomer, onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/churn");
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · CHURN" title={T(isID, "Intelijen Churn", "Churn Intelligence")}
        description={{ id: "Siapa yang berisiko churn, berapa nilai yang dipertaruhkan, dan aksi apa yang disarankan.", en: "Who may churn, how much value is at stake, and which action is recommended." }} />
      <FlowSteps isID={isID} onNavigate={onNavigate} current="Churn Intelligence" />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available === false && <Missing isID={isID} />}
      {payload.available && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {(payload.bands || []).map((b) => (
              <MetricCard key={b.band} tone={b.band === "VERY_HIGH" ? "accent" : "default"} label={isID ? `Risiko ${b.label_id} (${b.band})` : `${b.band} risk`} value={formatCount(b.customers)} note={`CLV ${T(isID, "berisiko", "at risk")} ${short(b.clv_at_risk)} · rata-rata ${formatPercent(b.avg_churn_prob)}`} />
            ))}
          </div>
          <p className="text-xs text-[#718198]">{payload.band_rule}{payload.not_scored ? ` · ${formatCount(payload.not_scored)} ${T(isID, "pelanggan tidak diskor (> 180 hari tanpa transaksi atau belum bertransaksi)", "customers not scored (> 180 days without a purchase, or no purchase yet)")}` : ""}</p>
          <ChurnClassificationCard isID={isID} c={payload.classification} />
          <RiskHandoffCard isID={isID} />
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Probabilitas churn per lifecycle", "Churn probability by lifecycle")}>
              <ApiChart data={(payload.by_lifecycle || []).map((r) => ({ ...r, pct: Number((r.avg_churn_prob * 100).toFixed(1)) }))} categoryKey="segment" series={[{ key: "pct", name: "%", color: "#B42318" }]} valueFormatter={(v) => `${v}%`} />
            </Card>
            <Card title={T(isID, "CLV berisiko per tier", "CLV at risk by tier")}>
              <ApiChart data={payload.by_tier} categoryKey="tier" series={[{ key: "clv_at_risk", name: "CLV at risk", color: "#B45309" }]} valueFormatter={short} />
            </Card>
          </div>
          <Card title={T(isID, "Aksi NBA untuk pelanggan risiko tinggi", "NBA actions for high-risk customers")}>
            <div className="flex flex-wrap gap-2">
              {(payload.high_risk_actions || []).map((a) => <span key={a.action} className="rounded-full bg-[#F3F8FE] px-3 py-1.5 text-sm text-[#1E4E7E]"><strong>{formatCount(a.customers)}</strong> · {a.action}</span>)}
            </div>
          </Card>
          <CustomerList isID={isID} title={T(isID, "Prioritas: nilai berisiko terbesar", "Priority: largest value at risk")} sort="risk_value" show={["churn", "risk"]} onOpenCustomer={onOpenCustomer} />
        </>
      )}
    </div>
  );
}

export function ClvPage({ language, onOpenCustomer, onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/clv");
  const t = payload.totals || {};
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · CLV" title={T(isID, "CLV & Profitabilitas", "CLV & Profitability")}
        description={{ id: "Nilai pelanggan dan pembagian tier CLV berdasarkan kuartil.", en: "Customer value and CLV tiers by quartile." }} />
      <FlowSteps isID={isID} onNavigate={onNavigate} />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available === false && <Missing isID={isID} />}
      {payload.available && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <MetricCard tone="accent" label={T(isID, "Total CLV", "Total CLV")} value={short(t.total_clv)} />
            <MetricCard label={T(isID, "Rata-rata CLV", "Average CLV")} value={short(t.avg_clv)} />
            <MetricCard label={T(isID, "Median CLV", "Median CLV")} value={short(t.median_clv)} />
          </div>
          <Card title={T(isID, "Tier CLV", "CLV tiers")}>
            <Table rows={payload.tiers} columns={[
              { label: "Tier", key: "tier" },
              { label: T(isID, "Pelanggan", "Customers"), render: (r) => formatCount(r.customers) },
              { label: T(isID, "Rentang CLV", "CLV range"), render: (r) => `${short(r.min_clv)} – ${short(r.max_clv)}` },
              { label: T(isID, "Rata-rata CLV", "Avg CLV"), render: (r) => short(r.avg_clv) },
              { label: "Total CLV", render: (r) => short(r.total_clv) },
              { label: "AOV", render: (r) => short(r.avg_aov) },
              { label: T(isID, "Transaksi", "Transactions"), render: (r) => Number(r.avg_transactions || 0).toFixed(1) },
            ]} />
            <p className="mt-2 text-xs text-[#718198]">{payload.tier_rule}</p>
          </Card>
          <Card title={T(isID, "CLV per lifecycle", "CLV by lifecycle")}>
            <ApiChart data={payload.by_lifecycle} categoryKey="segment" series={[{ key: "avg_clv", name: T(isID, "Rata-rata CLV", "Avg CLV"), color: "#16805D" }]} valueFormatter={short} />
          </Card>
          <CustomerList isID={isID} title={T(isID, "Pelanggan dengan CLV tertinggi", "Highest-CLV customers")} sort="clv" show={["churn"]} onOpenCustomer={onOpenCustomer} />
        </>
      )}
    </div>
  );
}

export function MembershipPage({ language, onOpenCustomer, onNavigate }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/membership");
  const counts = Object.fromEntries((payload.validity || []).map((v) => [v.status, v.customers]));
  const renewal = payload.renewal || {};
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · MEMBERSHIP" title={T(isID, "Membership & Perpanjangan", "Membership & Renewal")}
        description={{ id: "Membership berlaku 60 hari sejak transaksi terakhir dan otomatis diperpanjang saat pelanggan belanja lagi.", en: "Membership is valid for 60 days after the last purchase and renews automatically on every purchase." }} />
      <FlowSteps isID={isID} onNavigate={onNavigate} />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available === false && <Missing isID={isID} />}
      {payload.available && (
        <>
          <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
            <MetricCard label={T(isID, "Aktif", "Active")} value={formatCount(counts["Aktif"])} note={T(isID, `per ${payload.observation_cutoff}`, `as of ${payload.observation_cutoff}`)} />
            <MetricCard tone="accent" label={T(isID, "Hampir habis (≤ 10 hari)", "Expiring (≤ 10 days)")} value={formatCount(counts["Hampir habis"])} />
            <MetricCard label={T(isID, "Kedaluwarsa", "Expired")} value={formatCount(counts["Kedaluwarsa"])} />
            <MetricCard label={T(isID, "Kandidat perpanjangan", "Renewal candidates")} value={formatCount(renewal.candidates)} note={`CLV ${short(renewal.candidate_clv)} · ${T(isID, "peluang beli lagi", "repeat-buy")} ${formatPercent(renewal.avg_repeat_buy)}`} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Status membership per tier", "Membership status by tier")}>
              <ApiChart data={payload.by_tier} categoryKey="tier" series={[
                { key: "aktif", name: "Aktif", color: "#16805D" },
                { key: "hampir_habis", name: "Hampir habis", color: "#B45309" },
                { key: "kedaluwarsa", name: "Kedaluwarsa", color: "#B42318" },
              ]} valueFormatter={formatCount} />
            </Card>
            <Card title={T(isID, "Sisa hari membership (−30 s.d. 60)", "Days left (−30 to 60)")}>
              <ApiChart data={payload.expiry_days} categoryKey="days_left" series={[{ key: "customers", name: T(isID, "Pelanggan", "Customers"), color: "#1455A0" }]} valueFormatter={formatCount} />
            </Card>
          </div>
          <CustomerList isID={isID} title={T(isID, "Kandidat perpanjangan: hampir habis atau baru kedaluwarsa ≤ 30 hari", "Renewal candidates: expiring or expired ≤ 30 days ago")} sort="expiry" show={["membership", "propensity"]} extraParams={{ renewal_candidates: true }} onOpenCustomer={onOpenCustomer} />
        </>
      )}
    </div>
  );
}

export function ComplaintPage({ language, onOpenCustomer }) {
  const isID = language === "Bahasa Indonesia";
  const { payload, ...req } = usePayload("/api/insights/crm/complaints");
  const [priority, setPriority] = useState("");
  const [category, setCategory] = useState("");
  const [offset, setOffset] = useState(0);
  const open = useApi("/api/insights/crm/complaints/open", { priority, category, limit: PAGE, offset });
  const k = payload.kpi || {};
  const list = open.data || {};
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="CRM · COMPLAINTS" title={T(isID, "Manajemen Komplain", "Complaint Management")}
        description={{ id: "Pelanggan dengan komplain terbuka otomatis diblokir dari aksi komersial sampai komplainnya selesai.", en: "Customers with an open complaint are blocked from commercial actions until it is resolved." }} />
      <ApiState loading={req.loading} error={req.error} retry={req.retry} language={language} />
      {payload.available && (
        <>
          <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
            <MetricCard label={T(isID, "Total tiket", "Tickets")} value={formatCount(k.tickets)} />
            <MetricCard tone="accent" label={T(isID, "Masih terbuka", "Open")} value={formatCount(k.open_tickets)} />
            <MetricCard label={T(isID, "Rata-rata penyelesaian", "Avg resolution")} value={`${Math.round(k.avg_resolution_days ?? 0)} ${T(isID, "hari", "days")}`} />
            <MetricCard label={T(isID, "Pelanggan diblokir", "Customers blocked")} value={formatCount(k.customers_blocked)} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Per kategori", "By category")}>
              <Table rows={payload.by_category} columns={[
                { label: T(isID, "Kategori", "Category"), key: "category" },
                { label: T(isID, "Tiket", "Tickets"), render: (r) => formatCount(r.tickets) },
                { label: T(isID, "Terbuka", "Open"), render: (r) => formatCount(r.open_tickets) },
                { label: T(isID, "Hari selesai", "Days to resolve"), render: (r) => Math.round(r.avg_resolution_days ?? 0) },
              ]} />
            </Card>
            <Card title={T(isID, "Tiket dibuka vs selesai per bulan", "Opened vs resolved per month")}>
              <ApiChart data={payload.monthly} categoryKey="month" type="line" series={[{ key: "opened", name: T(isID, "Dibuka", "Opened"), color: "#B42318" }, { key: "resolved", name: T(isID, "Selesai", "Resolved"), color: "#16805D" }]} valueFormatter={formatCount} />
            </Card>
          </div>
          <Card title={T(isID, "Komplain terbuka (prioritas tertinggi dulu)", "Open complaints (highest priority first)")}>
            <div className="grid gap-3 sm:grid-cols-3">
              <SelectField label={T(isID, "Prioritas", "Priority")} value={priority} onChange={(v) => { setPriority(v); setOffset(0); }} allLabel={T(isID, "Semua", "All")} options={["High", "Medium", "Low"]} />
              <SelectField label={T(isID, "Kategori", "Category")} value={category} onChange={(v) => { setCategory(v); setOffset(0); }} allLabel={T(isID, "Semua", "All")} options={(payload.by_category || []).map((c) => c.category)} />
            </div>
            <div className="mt-3">
              <ApiState loading={open.loading} error={open.error} retry={open.retry} empty={open.data && !(list.items || []).length} />
              {(list.items || []).length > 0 && (
                <Table rows={list.items} onRow={onOpenCustomer ? (r) => r.golden_customer_id && onOpenCustomer(r.golden_customer_id) : undefined} columns={[
                  { label: T(isID, "Tiket", "Ticket"), key: "ticket_id" },
                  { label: T(isID, "Pelanggan", "Customer"), render: (r) => (<div>{r.customer_name}<p className="font-mono text-xs text-[#8290A1]">{r.customer_id}</p></div>) },
                  { label: T(isID, "Kategori", "Category"), key: "category" },
                  { label: T(isID, "Prioritas", "Priority"), render: (r) => <StatusBadge value={r.priority === "High" ? "REJECTED" : r.priority === "Medium" ? "PENDING" : "DRAFT"} label={r.priority} /> },
                  { label: T(isID, "Lama terbuka", "Open for"), render: (r) => `${r.days_open} ${T(isID, "hari", "days")}` },
                  { label: "Lifecycle / CLV", render: (r) => (<div>{r.lifecycle_status || "—"}<p className="text-xs text-[#8290A1]">{r.clv_tier || ""}</p></div>) },
                ]} />
              )}
            </div>
            <div className="mt-3 flex items-center justify-between text-xs text-[#718198]">
              <span>{formatCount(list.total)} {T(isID, "tiket terbuka", "open tickets")}</span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0} onClick={() => setOffset((v) => Math.max(0, v - PAGE))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="prev"><ArrowLeft size={14} /></button>
                <button type="button" disabled={list.total == null || offset + PAGE >= list.total} onClick={() => setOffset((v) => v + PAGE)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="next"><ArrowRight size={14} /></button>
              </div>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}

export function ForecastPage({ language }) {
  const isID = language === "Bahasa Indonesia";
  const [reach, setReach] = useState(2000);
  const [uplift, setUplift] = useState(10);
  const request = useApi("/api/insights/sales/forecast", { reach, uplift_pct: uplift });
  const payload = request.data || {};
  const toB = (v) => (v == null ? null : v / 1e9);
  const series = (payload.series || []).map((p) => ({
    ...p, actual_m: toB(p.actual), forecast_m: toB(p.forecast), lower_m: toB(p.lower), upper_m: toB(p.upper), campaign_m: toB(p.with_campaign),
  }));
  const future = payload.forecast || [];
  const sc = payload.scenario || {};
  const pct = (v) => (v == null ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`);
  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="SALES · FORECAST" title={T(isID, "Peramalan Revenue", "Revenue Forecasting")}
        description={{ id: "Perkiraan revenue 3 bulan ke depan dari penggeraknya: pelanggan lama × peluang tetap belanja (model churn), kohort pelanggan baru, dan akuisisi. Lengkap dengan revenue at risk, skenario campaign, dan uji mundur.",
          en: "3-month revenue forecast from its drivers: existing customers × chance they keep buying (churn model), new-customer cohorts and acquisition, with revenue at risk, a campaign scenario and backtests." }} />
      <ApiState loading={request.loading} error={request.error} retry={request.retry} language={language} />
      {payload.available === false && <Notice tone="warn">{payload.reason}</Notice>}
      {payload.available && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard tone="accent" label={T(isID, "Perkiraan 3 bulan ke depan", "Next 3 months")} value={short(payload.next_quarter_total)}
              note={`${T(isID, "rentang", "range")} ${short(payload.next_quarter_range?.[0])} – ${short(payload.next_quarter_range?.[1])}`} />
            <MetricCard label={T(isID, "Revenue at risk dari churn", "Revenue at risk from churn")} value={short(payload.revenue_at_risk_total)}
              note={T(isID, "yang hilang dari pelanggan lama karena churn, 3 bulan", "lost from existing customers through churn, 3 months")} />
            <MetricCard label={T(isID, "Dengan campaign (skenario)", "With campaign (scenario)")} value={short(sc.with_campaign_total)}
              note={`+${short(sc.incremental_total)} · ${formatCount(sc.reach)} ${T(isID, "pelanggan", "customers")}, uplift ${sc.uplift_pct}%`} />
            <MetricCard label={T(isID, "Error uji mundur (MAPE)", "Backtest error (MAPE)")} value={formatPercent(payload.backtest_mape)}
              note={`${T(isID, "metode tren lama", "old trend method")}: ${formatPercent(payload.linear_backtest_mape)}`} />
          </div>

          <Card title={T(isID, "Revenue aktual dan perkiraan (miliar Rp)", "Actual and forecast revenue (Rp billion)")}>
            <ApiChart data={series} categoryKey="month" type="line" series={[
              { key: "actual_m", name: T(isID, "Aktual", "Actual"), color: "#1455A0" },
              { key: "forecast_m", name: T(isID, "Perkiraan baseline", "Baseline forecast"), color: "#16805D" },
              { key: "lower_m", name: T(isID, "Batas bawah", "Lower"), color: "#A0AEC0" },
              { key: "upper_m", name: T(isID, "Batas atas", "Upper"), color: "#A0AEC0" },
              { key: "campaign_m", name: T(isID, "Dengan campaign", "With campaign"), color: "#B7791F" },
            ]} valueFormatter={(v) => (v == null ? "—" : Number(v).toFixed(1))} />
            <p className="mt-2 text-xs text-[#718198]">{T(isID, "Bulan terakhir data (Juni) berakhir", "Data ends")} {payload.data_end}.</p>
          </Card>

          <Card title={T(isID, "Rincian per bulan", "Monthly breakdown")}>
            <Table rows={future} columns={[
              { label: T(isID, "Bulan", "Month"), key: "month" },
              { label: T(isID, "Perkiraan", "Forecast"), render: (r) => short(r.forecast) },
              { label: T(isID, "Rentang", "Range"), render: (r) => `${short(r.lower)} – ${short(r.upper)} (±${(r.range_pct * 100).toFixed(0)}%)` },
              { label: T(isID, "Pelanggan lama", "Existing"), render: (r) => short(r.existing) },
              { label: T(isID, "Kohort < 3 bln", "Cohorts < 3m"), render: (r) => short(r.recent_cohorts) },
              { label: T(isID, "Akuisisi baru", "New acquisition"), render: (r) => short(r.acquisition) },
              { label: T(isID, "Revenue at risk", "Revenue at risk"), render: (r) => short(r.revenue_at_risk) },
              { label: T(isID, "Dengan campaign", "With campaign"), render: (r) => `${short(r.with_campaign)} (+${short(r.campaign_delta)})` },
            ]} />
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Skenario campaign retensi", "Retention campaign scenario")}>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-sm">
                  <span className="font-medium text-[#334E68]">{T(isID, "Jumlah pelanggan sasaran", "Customers targeted")}</span>
                  <input type="number" min={0} max={50000} step={100} value={reach} onChange={(e) => setReach(Math.max(0, Number(e.target.value) || 0))}
                    className="mt-1 w-full rounded-md border border-[#C9D4E1] px-3 py-2" />
                </label>
                <label className="text-sm">
                  <span className="font-medium text-[#334E68]">{T(isID, "Penurunan peluang churn (%)", "Churn reduction (%)")}</span>
                  <input type="number" min={0} max={50} step={1} value={uplift} onChange={(e) => setUplift(Math.min(50, Math.max(0, Number(e.target.value) || 0)))}
                    className="mt-1 w-full rounded-md border border-[#C9D4E1] px-3 py-2" />
                </label>
              </div>
              <p className="mt-3 text-sm text-[#52677F]">
                {T(isID,
                  `Sasaran = ${formatCount(sc.reach)} pelanggan lama dengan revenue at risk terbesar. Tanpa campaign ${short(payload.next_quarter_total)}, dengan campaign ${short(sc.with_campaign_total)} (+${short(sc.incremental_total)}).`,
                  `Targets = the ${formatCount(sc.reach)} existing customers with the most revenue at risk. Without campaign ${short(payload.next_quarter_total)}, with campaign ${short(sc.with_campaign_total)} (+${short(sc.incremental_total)}).`)}
              </p>
              <p className="mt-2 text-xs text-[#718198]">{sc.note}</p>
            </Card>
            <Card title={T(isID, "Penggerak utama (key drivers)", "Key drivers")}>
              <ul className="space-y-2 text-sm">
                {(payload.drivers || []).map((d) => (
                  <li key={d.driver} className="flex flex-wrap justify-between gap-2 border-b border-[#EEF2F6] pb-2">
                    <span className="text-[#334E68]">{d.driver}<span className="block text-xs text-[#718198]">{d.detail}</span></span>
                    <strong className="text-[#102A43]">{d.value < 1 ? `${(d.value * 100).toFixed(1)}%` : d.value >= 1e6 ? short(d.value) : formatCount(Math.round(d.value))}</strong>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <Card title={T(isID, "Perkiraan per segmen (3 bulan)", "Forecast by segment (3 months)")}>
            <Table rows={payload.segments || []} columns={[
              { label: T(isID, "Segmen", "Segment"), key: "segment" },
              ...future.map((f, i) => ({ label: f.month, render: (r) => short(r.months[i]) })),
              { label: T(isID, "Total", "Total"), render: (r) => short(r.total) },
            ]} />
          </Card>

          <Card title={T(isID, "Uji mundur: perkiraan vs aktual", "Backtest: forecast vs actual")}>
            <Table rows={(payload.backtests || []).flatMap((b) => b.months.map((m) => ({ ...m, cutoff: b.cutoff })))} columns={[
              { label: T(isID, "Dibuat per", "Made as of"), key: "cutoff" },
              { label: T(isID, "Bulan ke-", "Month"), key: "k" },
              { label: T(isID, "Aktual", "Actual"), render: (r) => short(r.actual) },
              { label: T(isID, "Metode ini", "This method"), render: (r) => `${short(r.forecast)} (${pct(r.error)})` },
              { label: T(isID, "Tren lama", "Old trend"), render: (r) => `${short(r.linear_forecast)} (${pct(r.linear_error)})` },
            ]} />
          </Card>

          <Card title={T(isID, "Asumsi, versi, dan keterbatasan", "Assumptions, version and limits")}>
            <ul className="list-disc space-y-1 pl-5 text-sm text-[#334E68]">
              {(payload.assumptions || []).map((a) => <li key={a}>{a}</li>)}
            </ul>
            <p className="mt-3 text-xs text-[#718198]">
              {payload.version} · {T(isID, "model churn", "churn model")} {payload.churn_model_version} · {T(isID, "dihitung", "computed")} {payload.generated_at?.replace("T", " ")} UTC · {payload.method}
            </p>
          </Card>
        </>
      )}
    </div>
  );
}
