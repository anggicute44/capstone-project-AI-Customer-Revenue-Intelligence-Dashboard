import { useState } from "react";
import { ArrowLeft, ArrowRight, Send, ShieldCheck, Sparkles } from "lucide-react";
import { ApiState } from "./ApiData";
import { MetricCard, Notice, SelectField, StatusBadge } from "./WorkflowUi";
import OfferPicker from "./OfferPicker";
import { newRequestId } from "../data/workflowOptions";
import useApi from "../hooks/useApi";
import { getApiResponse, postApi } from "../services/api";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";

const T = (isID, id, en) => (isID ? id : en);
const PAGE = 15;
const CONTACT_CHANNELS = ["WhatsApp", "Email", "SMS", "Push Notification"];
const CHECK_LABEL = {
  CONSENT: { id: "Tanpa consent", en: "No consent" },
  COMPLAINT: { id: "Komplain terbuka", en: "Open complaint" },
  ELIGIBILITY: { id: "Holdout kampanye lain", en: "Held out elsewhere" },
  FREQUENCY_CAP: { id: "Batas frekuensi", en: "Frequency cap" },
  ALREADY_CONTACTED: { id: "Sudah dihubungi", en: "Already contacted" },
};
const checkLabel = (isID, key) => (CHECK_LABEL[key] ? T(isID, CHECK_LABEL[key].id, CHECK_LABEL[key].en) : key);
const short = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  if (Math.abs(n) >= 1e9) return `Rp ${(n / 1e9).toFixed(1)} M`;
  if (Math.abs(n) >= 1e6) return `Rp ${(n / 1e6).toFixed(1)} jt`;
  return formatCurrency(n);
};

function Input({ label, value, onChange, type = "text", ...rest }) {
  return (
    <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
      {label}
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]" {...rest} />
    </label>
  );
}

/* ------------------------------------------------------------------ CRM side */

export function RiskHandoffCard({ isID }) {
  const [page, setPage] = useState(0);
  const [lifecycle, setLifecycle] = useState("");
  const [name, setName] = useState("");
  const [search, setSearch] = useState("");
  const [topN, setTopN] = useState(10);
  const [minProb, setMinProb] = useState(0.7);
  const [unpicked, setUnpicked] = useState([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const n = Math.min(2000, Math.max(1, Number(topN) || 1));
  const p = Math.min(1, Math.max(0, Number(minProb) || 0));
  // The table shows exactly the candidates the filter selects (top N, churn >= minimum, lifecycle),
  // already skipping customers in an active campaign. All of them start ticked.
  const preview = useApi("/api/workflow/risk-lists/preview", { top_n: n, min_churn_prob: p, lifecycle_status: lifecycle || undefined, search: search.trim() || undefined });
  const lists = useApi("/api/workflow/risk-lists");
  const candidates = preview.data?.items || [];
  const filterKey = `${n}|${p}|${lifecycle}|${search.trim()}`;
  const [lastKey, setLastKey] = useState(filterKey);
  if (lastKey !== filterKey) {
    setLastKey(filterKey);
    setUnpicked([]);
    setPage(0);
  }
  const picked = candidates.map((r) => r.customer_id).filter((id) => !unpicked.includes(id));
  const allPicked = candidates.length > 0 && picked.length === candidates.length;
  const rows = candidates.slice(page * PAGE, (page + 1) * PAGE);
  const toggle = (id) => setUnpicked((u) => (u.includes(id) ? u.filter((x) => x !== id) : [...u, id]));
  const toggleAll = () => setUnpicked(allPicked ? candidates.map((r) => r.customer_id) : []);

  async function send() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi("/api/workflow/risk-lists", {
        request_id: newRequestId(),
        name: name.trim().length >= 3 ? name.trim() : `Pilihan CRM (${picked.length} pelanggan)`,
        customer_ids: picked, top_n: n, min_churn_prob: p, lifecycle_status: lifecycle || null,
      });
      setNotice({ tone: "success", text: T(isID,
        `${formatCount(result.data.customers)} pelanggan terkirim ke Marketing (${result.data.list_id}). Langkah CRM selesai; Marketing melanjutkan di menu Retention Journey.`,
        `${formatCount(result.data.customers)} customers sent to Marketing (${result.data.list_id}). CRM is done; Marketing continues in Retention Journey.`) });
      setName("");
      setUnpicked([]);
      lists.retry();
      preview.retry();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  const skipped = preview.data?.skipped_in_active_campaign || 0;
  return (
    <section className="rounded-xl border-2 border-[#BFD8F2] bg-white p-5 shadow-sm">
      <div className="flex items-center gap-2">
        <Send size={18} className="text-[#1455A0]" />
        <h2 className="font-semibold text-[#102A43]">{T(isID, "Pelanggan berisiko → kirim ke Marketing", "At-risk customers → send to Marketing")}</h2>
      </div>
      <p className="mt-1 text-sm text-[#52677F]">
        {T(isID, "1) Atur filter. 2) Tabel langsung berisi tepat N pelanggan sesuai filter, semua sudah dicentang. 3) Hapus centang yang tidak ingin dikirim. 4) Klik tombol hijau. CRM hanya memilih; kampanye dibuat dan dijalankan oleh Marketing.",
          "1) Set the filter. 2) The table holds exactly the N matching customers, all ticked. 3) Untick anyone you don't want. 4) Click the green button. CRM only picks; Marketing builds and runs the campaign.")}
      </p>

      <div className="mt-4 grid gap-3 rounded-lg bg-[#F7F9FC] p-3 md:grid-cols-2 xl:grid-cols-5">
        <Input label={T(isID, "Cari pelanggan (nama / ID)", "Find customer (name / ID)")} value={search} onChange={setSearch} placeholder={T(isID, "mis. Najwa atau GLD12244", "e.g. Najwa or GLD12244")} />
        <Input label={T(isID, "Ambil N teratas", "Take top N")} type="number" min={1} max={2000} value={topN} onChange={setTopN} />
        <Input label={T(isID, "Peluang churn minimum (0–1)", "Minimum churn probability (0–1)")} type="number" step="0.05" min={0} max={1} value={minProb} onChange={setMinProb} />
        <SelectField label="Lifecycle" value={lifecycle} onChange={setLifecycle} allLabel={T(isID, "Semua", "All")}
          options={["At Risk Customers", "Dormant Customers", "Active Customers", "Loyal Customers", "New Customers", "Reactivated Customers"]} />
        <Input label={T(isID, "Nama daftar (opsional)", "List name (optional)")} value={name} onChange={setName} placeholder={T(isID, "mis. Risiko tinggi Desember", "e.g. High risk December")} />
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-[#102A43]">
          <strong>{formatCount(candidates.length)}</strong> {T(isID, "pelanggan sesuai filter", "customers match the filter")}
          {candidates.length < n && preview.data ? T(isID, ` (diminta ${n}, hanya ${candidates.length} yang memenuhi)`, ` (asked ${n}, only ${candidates.length} qualify)`) : ""}
          {" · "}<strong className="text-[#16805D]">{formatCount(picked.length)}</strong> {T(isID, "dicentang", "ticked")}
          {skipped > 0 && <span className="text-xs text-[#B45309]"> · {formatCount(skipped)} {T(isID, "dilewati karena sudah dalam kampanye aktif", "skipped: already in an active campaign")}</span>}
        </p>
        <button type="button" disabled={busy || picked.length === 0} onClick={send}
          className="rounded-md bg-[#16805D] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
          {T(isID, `Kirim ${picked.length} pelanggan ke Marketing`, `Send ${picked.length} customers to Marketing`)}
        </button>
      </div>

      <div className="mt-3 overflow-x-auto">
        <ApiState loading={preview.loading} error={preview.error} retry={preview.retry} empty={preview.data && !candidates.length} />
        {rows.length > 0 && (
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>
                <th className="px-3 py-2.5"><label className="flex items-center gap-1.5"><input type="checkbox" checked={allPicked} onChange={toggleAll} aria-label="select all" />{T(isID, `Semua ${candidates.length}`, `All ${candidates.length}`)}</label></th>
                <th className="px-3 py-2.5">{T(isID, "Pelanggan", "Customer")}</th>
                <th className="px-3 py-2.5">{T(isID, "Peluang churn", "Churn probability")}</th>
                <th className="px-3 py-2.5">Lifecycle</th>
                <th className="px-3 py-2.5">CLV</th>
                <th className="px-3 py-2.5">{T(isID, "Transaksi terakhir", "Last purchase")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.customer_id} className={`border-t border-[#E3E8EF] ${picked.includes(r.customer_id) ? "bg-[#F1FAF5]" : ""}`}>
                  <td className="px-3 py-2.5"><input type="checkbox" checked={picked.includes(r.customer_id)} onChange={() => toggle(r.customer_id)} aria-label={r.customer_id} /></td>
                  <td className="px-3 py-2.5"><p className="font-medium text-[#102A43]">{r.customer_name}</p><p className="font-mono text-xs text-[#8290A1]">{r.golden_customer_id} · {r.customer_id}</p></td>
                  <td className="px-3 py-2.5 font-semibold text-[#B42318]">{formatPercent(r.churn_prob)}</td>
                  <td className="px-3 py-2.5">{r.lifecycle_status}</td>
                  <td className="px-3 py-2.5">{short(r.clv)}<p className="text-xs text-[#8290A1]">{r.clv_tier}</p></td>
                  <td className="px-3 py-2.5">{r.last_transaction_date || "—"}<p className="text-xs text-[#8290A1]">{r.recency_days != null ? T(isID, `${r.recency_days} hari lalu`, `${r.recency_days} days ago`) : ""}</p></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {candidates.length > PAGE && (
        <div className="mt-3 flex items-center justify-end gap-2 text-xs text-[#718198]">
          <span>{page * PAGE + 1}–{Math.min((page + 1) * PAGE, candidates.length)} / {candidates.length}</span>
          <button type="button" disabled={page === 0} onClick={() => setPage((v) => v - 1)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="prev"><ArrowLeft size={14} /></button>
          <button type="button" disabled={(page + 1) * PAGE >= candidates.length} onClick={() => setPage((v) => v + 1)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label="next"><ArrowRight size={14} /></button>
        </div>
      )}
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}

      {(lists.data?.items || []).length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold text-[#102A43]">{T(isID, "Daftar yang sudah dikirim", "Lists already sent")}</h3>
          <ul className="mt-2 divide-y divide-[#E3E8EF] text-sm">
            {lists.data.items.map((l) => (
              <li key={l.list_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span><span className="font-mono text-xs text-[#8290A1]">{l.list_id}</span> · {l.name} · {formatCount(l.customers)} {T(isID, "pelanggan", "customers")}</span>
                <span className="flex items-center gap-2">
                  <StatusBadge value={l.status === "OPEN" ? "SUBMITTED" : "COMPLETED"} label={l.status === "OPEN" ? T(isID, "Menunggu Marketing", "Waiting for Marketing") : T(isID, `Jadi kampanye ${l.campaign_id}`, `Campaign ${l.campaign_id}`)} />
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/* ------------------------------------------------------------ Marketing side */

function Eligibility({ isID, list, onCreated }) {
  const [channel, setChannel] = useState("WhatsApp");
  const [form, setForm] = useState({ name: "", offer_item_id: "", discount_pct: 15, valid_days: 14,
    branch_scope: "semua cabang", terms: "satu kali pakai per pelanggan", control_share: 0.2, backtest: false });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const check = useApi(`/api/workflow/risk-lists/${list.list_id}/eligibility`, { preferred_channel: channel });
  const data = check.data;
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));

  async function create() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi("/api/workflow/campaigns/from-risk-list", {
        request_id: newRequestId(), list_id: list.list_id,
        name: form.name.trim() || null, offer_item_id: form.offer_item_id || null,
        discount_pct: form.discount_pct === "" ? null : Number(form.discount_pct),
        valid_days: form.valid_days === "" ? null : Number(form.valid_days),
        branch_scope: form.branch_scope.trim() || null, terms: form.terms.trim() || null,
        preferred_channel: channel, control_share: Number(form.control_share), random_seed: 42,
        measurement_start: form.backtest ? "2026-05-01" : null,
        measurement_end: form.backtest ? "2026-06-29" : null,
      });
      onCreated(result);
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-4 space-y-4 rounded-lg border border-[#E3E8EF] bg-[#FBFCFE] p-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{T(isID, "Langkah 2 · Cek consent & frekuensi", "Step 2 · Check consent & frequency")}</p>
          <p className="text-sm text-[#52677F]">{T(isID, "Dicek sebelum pesan dibuat. Hanya pelanggan yang lolos yang masuk kampanye.", "Checked before any message is drafted. Only customers who pass enter the campaign.")}</p>
        </div>
        <div className="w-52"><SelectField label={T(isID, "Channel utama", "Preferred channel")} value={channel} onChange={setChannel} options={CONTACT_CHANNELS} /></div>
      </div>
      <ApiState loading={check.loading} error={check.error} retry={check.retry} />
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <MetricCard label={T(isID, "Dikirim CRM", "Sent by CRM")} value={formatCount(data.customers)} />
            <MetricCard tone="accent" label={T(isID, "Lolos", "Eligible")} value={formatCount(data.eligible)} note={Object.entries(data.eligible_channels || {}).map(([k, v]) => `${k} ${v}`).join(" · ")} />
            <MetricCard label={T(isID, "Dikeluarkan", "Excluded")} value={formatCount(data.blocked)} />
            <MetricCard label={T(isID, "Alasan", "Reasons")} value={Object.keys(data.blocked_by || {}).length || "0"} note={Object.entries(data.blocked_by || {}).map(([k, v]) => `${checkLabel(isID, k)} ${v}`).join(" · ") || T(isID, "Semua lolos", "All pass")} />
          </div>
          <details className="text-sm">
            <summary className="cursor-pointer font-semibold text-[#1455A0]">{T(isID, "Lihat hasil per pelanggan", "See per-customer results")}</summary>
            <div className="mt-2 max-h-72 overflow-auto">
              <table className="w-full min-w-[560px] text-left text-xs">
                <thead className="sticky top-0 bg-[#F7F9FC] font-semibold uppercase text-[#5A6B80]">
                  <tr><th className="px-2 py-2">{T(isID, "Pelanggan", "Customer")}</th><th className="px-2 py-2">Churn</th><th className="px-2 py-2">Channel</th><th className="px-2 py-2">Status</th></tr>
                </thead>
                <tbody>
                  {(data.rows || []).map((r) => (
                    <tr key={r.crm_customer_id} className="border-t border-[#E3E8EF]">
                      <td className="px-2 py-1.5">{r.customer_name}<span className="ml-1 font-mono text-[#8290A1]">{r.golden_customer_id}</span></td>
                      <td className="px-2 py-1.5">{formatPercent(r.churn_prob)}</td>
                      <td className="px-2 py-1.5">{r.channel}</td>
                      <td className="px-2 py-1.5">{r.eligible ? <StatusBadge value="ALLOWED" label={T(isID, "Lolos", "Eligible")} /> : <StatusBadge value="BLOCKED" label={r.blocked_by.map((k) => checkLabel(isID, k)).join(", ")} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>

          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{T(isID, "Langkah 3 · Buat draf kampanye", "Step 3 · Create the campaign draft")}</p>
            <div className="mt-2 grid gap-3 md:grid-cols-4">
              <Input label={T(isID, "Nama kampanye", "Campaign name")} value={form.name} onChange={set("name")} placeholder={`Retensi — ${list.name}`} />
              <OfferPicker isID={isID} value={form.offer_item_id} onChange={set("offer_item_id")} />
              <Input label={T(isID, "Diskon % (>20% butuh persetujuan, maks 30%)", "Discount % (>20% needs approval, max 30%)")} type="number" min={0} max={30} value={form.discount_pct} onChange={set("discount_pct")} />
              <Input label={T(isID, "Berlaku (hari)", "Valid (days)")} type="number" min={1} max={90} value={form.valid_days} onChange={set("valid_days")} />
              <Input label={T(isID, "Cabang", "Branches")} value={form.branch_scope} onChange={set("branch_scope")} />
              <Input label={T(isID, "Syarat", "Terms")} value={form.terms} onChange={set("terms")} />
              <Input label={T(isID, "Porsi kontrol (0,05–0,5)", "Control share (0.05–0.5)")} type="number" step="0.05" min={0.05} max={0.5} value={form.control_share} onChange={set("control_share")} />
              <label className="flex items-center gap-2 text-xs font-semibold text-[#52677F]">
                <input type="checkbox" checked={form.backtest} onChange={(e) => set("backtest")(e.target.checked)} />
                {T(isID, "Uji mundur 1 Mei–29 Jun 2026 (data transaksi berakhir 29 Jun)", "Backtest 1 May–29 Jun 2026 (transactions end 29 Jun)")}
              </label>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <button type="button" disabled={busy || !data.eligible || !form.offer_item_id} onClick={create} className="rounded-md bg-[#1455A0] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
                {T(isID, `Buat draf untuk ${formatCount(data.eligible)} pelanggan yang lolos`, `Create draft for ${formatCount(data.eligible)} eligible customers`)}
              </button>
              <span className="text-xs text-[#718198]">{T(isID, "Pesan dibuat di langkah berikutnya, belum ada yang dikirim.", "The message comes next; nothing is sent.")}</span>
            </div>
          </div>
        </>
      )}
      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
    </div>
  );
}

export function RiskListsPanel({ isID, onCampaignCreated }) {
  const lists = useApi("/api/workflow/risk-lists");
  const [openId, setOpenId] = useState(null);
  const [notice, setNotice] = useState(null);
  const items = lists.data?.items || [];
  const open = items.filter((l) => l.status === "OPEN");

  return (
    <section className="rounded-xl border-2 border-[#BFD8F2] bg-white p-5 shadow-sm">
      <div className="flex items-center gap-2">
        <ShieldCheck size={18} className="text-[#1455A0]" />
        <h2 className="font-semibold text-[#102A43]">{T(isID, "Langkah 1 · Daftar pelanggan berisiko dari CRM", "Step 1 · At-risk lists from CRM")}</h2>
      </div>
      <ApiState loading={lists.loading} error={lists.error} retry={lists.retry} />
      {lists.data && !open.length && (
        <p className="mt-2 text-sm text-[#52677F]">{T(isID, "Belum ada daftar baru. CRM mengirimnya dari halaman Churn Intelligence.", "No new list. CRM sends one from Churn Intelligence.")}</p>
      )}
      <div className="mt-3 space-y-3">
        {open.map((l) => (
          <div key={l.list_id} className="rounded-lg border border-[#E3E8EF] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-medium text-[#102A43]">{l.name}</p>
                <p className="text-xs text-[#718198]"><span className="font-mono">{l.list_id}</span> · {formatCount(l.customers)} {T(isID, "pelanggan", "customers")} · {T(isID, "rata-rata churn", "avg churn")} {formatPercent(l.avg_churn_prob)} · CLV {short(l.clv_total)} · {T(isID, "dari", "from")} {l.created_by_role.toUpperCase()}</p>
              </div>
              <button type="button" onClick={() => setOpenId(openId === l.list_id ? null : l.list_id)} className="rounded-md bg-[#1455A0] px-3 py-2 text-sm font-semibold text-white">
                {openId === l.list_id ? T(isID, "Tutup", "Close") : T(isID, "Proses daftar ini", "Process this list")}
              </button>
            </div>
            {openId === l.list_id && (
              <Eligibility isID={isID} list={l} onCreated={(result) => {
                setOpenId(null);
                setNotice(result.message);
                lists.retry();
                onCampaignCreated?.(result.data);
              }} />
            )}
          </div>
        ))}
      </div>
      {notice && <div className="mt-3"><Notice tone="success">{notice} {T(isID, "Lanjutkan ke langkah 4 di kartu kampanye di bawah.", "Continue with step 4 on the campaign card below.")}</Notice></div>}
    </section>
  );
}

const TONE_LABEL = { empati: { id: "Empati", en: "Empathy" }, manfaat: { id: "Manfaat", en: "Benefit" }, urgensi: { id: "Urgensi", en: "Urgency" } };

const FACT_LABELS = { offer_name: ["Penawaran", "Offer"], discount_pct: ["Diskon %", "Discount %"], valid_days: ["Berlaku (hari)", "Valid (days)"], branch_scope: ["Cabang", "Branches"], terms: ["Syarat", "Terms"] };

function FactPackagePanel({ isID, campaign, onChanged, canEdit }) {
  const facts = campaign.fact_package || {};
  const [form, setForm] = useState({ offer_item_id: facts.offer_item_id || "", discount_pct: facts.discount_pct ?? "", valid_days: facts.valid_days ?? "", branch_scope: facts.branch_scope || "", terms: facts.terms || "" });
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const editable = canEdit && ["DRAFT", "REJECTED"].includes(campaign.status);
  const esc = campaign.incentive;
  async function call(path, body) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi(`/api/workflow/campaigns/${campaign.campaign_id}/${path}`, body);
      setNotice({ tone: "success", text: result.message });
      onChanged();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }
  const save = () => call("fact-package", {
    offer_item_id: form.offer_item_id || null, discount_pct: form.discount_pct === "" ? null : Number(form.discount_pct),
    valid_days: form.valid_days === "" ? null : Number(form.valid_days), branch_scope: form.branch_scope || null, terms: form.terms || null,
  });
  return (
    <div className="mt-3 rounded-md border border-dashed border-[#C9D6E5] bg-white p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold text-[#52677F]">{T(isID, "Fact package — pesan hanya boleh memakai fakta ini", "Fact package — the message may only use these facts")}</p>
        {campaign.missing_facts?.length > 0
          ? <StatusBadge value="BLOCKED" label={`FACTS_INCOMPLETE: ${campaign.missing_facts.join(", ")}`} />
          : <StatusBadge value="ALLOWED" label={T(isID, "Lengkap", "Complete")} />}
      </div>
      {editable ? (
        <div className="mt-2 grid gap-2 md:grid-cols-6">
          <div className="md:col-span-2">
            <OfferPicker isID={isID} value={form.offer_item_id} legacyName={facts.offer_name} onChange={(v) => setForm((f) => ({ ...f, offer_item_id: v }))} />
          </div>
          {Object.keys(FACT_LABELS).filter((k) => k !== "offer_name").map((k) => (
            <Input key={k} label={T(isID, FACT_LABELS[k][0], FACT_LABELS[k][1])} value={form[k]} onChange={(v) => setForm((f) => ({ ...f, [k]: v }))} type={["discount_pct", "valid_days"].includes(k) ? "number" : "text"} />
          ))}
          <div className="flex items-end"><button type="button" disabled={busy || !form.offer_item_id} onClick={save} className="rounded-md border border-[#1455A0] px-3 py-2 text-sm font-semibold text-[#1455A0] disabled:opacity-40">{T(isID, "Simpan fakta", "Save facts")}</button></div>
        </div>
      ) : (
        <p className="mt-1 text-sm text-[#172033]">{Object.keys(FACT_LABELS).map((k) => `${T(isID, FACT_LABELS[k][0], FACT_LABELS[k][1])}: ${k === "offer_name" && facts.offer_item_id ? `${facts.offer_item_id} · ` : ""}${facts[k] ?? "—"}`).join(" · ")}</p>
      )}
      {esc && (
        <div className="mt-2 flex flex-wrap items-end gap-2 text-sm">
          <StatusBadge value={esc.status === "APPROVED" ? "ALLOWED" : esc.status === "PENDING" ? "SUBMITTED" : "BLOCKED"} label={`${T(isID, "Insentif", "Incentive")} ${esc.discount_pct}% · ${esc.status}`} />
          <span className="text-xs text-[#718198]">{T(isID, `Diskon di atas 20% butuh persetujuan peran lain; kedaluwarsa ${String(esc.expires_at).slice(0, 10)}.`, `Discounts above 20% need another role's approval; expires ${String(esc.expires_at).slice(0, 10)}.`)}</span>
          {esc.status === "PENDING" && !canEdit && (
            <>
              <Input label={T(isID, "Catatan", "Note")} value={note} onChange={setNote} />
              <button type="button" disabled={busy || note.length < 3} onClick={() => call("incentive", { approve: true, note })} className="rounded-md bg-[#16805D] px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">{T(isID, "Setujui insentif", "Approve incentive")}</button>
              <button type="button" disabled={busy || note.length < 3} onClick={() => call("incentive", { approve: false, note })} className="rounded-md bg-[#B42318] px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">{T(isID, "Tolak", "Reject")}</button>
            </>
          )}
          {esc.status === "PENDING" && canEdit && <span className="text-xs font-semibold text-[#B45309]">{T(isID, "Turunkan diskon ke ≤20% agar tidak perlu persetujuan peran lain.", "Lower the discount to ≤20% so no other role must approve.")}</span>}
        </div>
      )}
      {notice && <div className="mt-2"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
    </div>
  );
}

function VersionList({ isID, versions }) {
  if (!versions?.length) return null;
  return (
    <details className="mt-3 text-xs text-[#52677F]">
      <summary className="cursor-pointer font-semibold">{T(isID, `Riwayat versi pesan (${versions.length})`, `Message versions (${versions.length})`)}</summary>
      <ul className="mt-2 space-y-2">
        {versions.map((v) => (
          <li key={v.version} className="rounded border border-[#E3E8EF] p-2">
            <span className="font-semibold">v{v.version}</span> · {v.status} · {v.source} · {v.created_role} · {String(v.created_at).slice(0, 16)}
            {v.blocked_terms?.length > 0 && <span className="ml-1 font-semibold text-[#B42318]">[{v.blocked_terms.join("; ")}]</span>}
            <p className="mt-1 text-[#172033]">{v.content}</p>
            {v.review_note && <p className="text-[#718198]">{T(isID, "Catatan", "Note")}: {v.review_note}</p>}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function MessageStep({ isID, campaign, onChanged, canEdit }) {
  const [text, setText] = useState(campaign.message || "");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const status = campaign.message_status;
  const editable = canEdit && ["DRAFT", "REJECTED"].includes(campaign.status);

  async function call(path, body) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi(`/api/workflow/campaigns/${campaign.campaign_id}/message/${path}`, body);
      setText(result.data.message || "");
      setComment("");
      setNotice({ tone: "success", text: result.message });
      onChanged();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  const statusLabel = {
    NONE: T(isID, "Belum ada pesan", "No message yet"),
    AI_DRAFT: T(isID, "Draf AI — menunggu keputusan", "AI draft — awaiting decision"),
    APPROVED: T(isID, "Pesan disetujui", "Message approved"),
    REJECTED: T(isID, "Pesan ditolak", "Message rejected"),
    MANUAL: T(isID, "Ditulis manual", "Written manually"),
  }[status] || status;

  return (
    <div className="mt-4 rounded-lg border border-[#E3E8EF] bg-[#FBFCFE] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{T(isID, "Langkah 4 · Draf pesan AI (tidak terkirim otomatis)", "Step 4 · AI message draft (never sent automatically)")}</p>
        <StatusBadge value={status === "AI_DRAFT" ? "SUBMITTED" : status === "NONE" ? "DRAFT" : status === "MANUAL" ? "APPROVED" : status} label={statusLabel} />
      </div>
      <FactPackagePanel key={`${campaign.campaign_id}:${campaign.updated_at}`} isID={isID} campaign={campaign} onChanged={onChanged} canEdit={canEdit} />
      {editable && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={() => call("generate", {})} className="inline-flex items-center gap-1.5 rounded-md bg-[#5B3FD1] px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">
            <Sparkles size={15} /> {status === "NONE" ? T(isID, "Generate draf pesan", "Generate message draft") : T(isID, "Generate ulang", "Regenerate")}
          </button>
          {(campaign.message_variants || []).map((v) => (
            <button key={v.tone} type="button" disabled={busy} title={v.reason} onClick={() => call("generate", { tone: v.tone })}
              className={`rounded-md border px-3 py-2 text-xs font-semibold ${campaign.message_source === `AI_TEMPLATE:${v.tone}` ? "border-[#5B3FD1] bg-[#F1EDFD] text-[#5B3FD1]" : "border-[#DCE3EC] text-[#52677F]"}`}>
              {T(isID, TONE_LABEL[v.tone].id, TONE_LABEL[v.tone].en)}{v.recommended ? " ★" : ""}
            </button>
          ))}
        </div>
      )}
      {status === "NONE" && !editable && (
        <p className="mt-3 text-sm text-[#52677F]">{T(isID, "Draf pesan belum dibuat. Marketing membuat dan menyetujuinya sebelum kampanye diajukan.", "No draft yet. Marketing writes and approves it before the campaign is submitted.")}</p>
      )}
      {(status !== "NONE" || editable) && (
        <>
          {status === "AI_DRAFT" && editable && (
            <p className="mt-3 text-xs font-semibold text-[#5B3FD1]">{T(isID, "Draf di bawah sudah dibuat otomatis dari fact package. Baca, ubah bila perlu, lalu Setujui atau Tolak.", "The draft below was prepared from the fact package. Read it, edit if needed, then Approve or Reject.")}</p>
          )}
          <textarea value={text} onChange={(e) => setText(e.target.value)} disabled={!editable}
            className="mt-2 min-h-24 w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm disabled:bg-[#F7F9FC]"
            placeholder={T(isID, "Klik \"Generate draf pesan\", atau tulis pesan sendiri di sini (tanpa AI). Pakai {nama} untuk nama pelanggan.", "Click \"Generate message draft\", or write your own message here (no AI). Use {nama} for the customer name.")} />
        </>
      )}
      {(campaign.message_variants || []).find((v) => campaign.message_source === `AI_TEMPLATE:${v.tone}`) && (
        <p className="mt-1 text-xs text-[#718198]">
          {(campaign.message_variants || []).find((v) => campaign.message_source === `AI_TEMPLATE:${v.tone}`).reason} {T(isID, "{nama} diganti nama pelanggan saat dikirim. Draf dibuat oleh generator template dari fact package (tanpa LLM eksternal); klaim terlarang, atribut terbatas, dan angka di luar fact package diblokir.", "{nama} is replaced by the customer's name at send time. Drafted by a template generator from the fact package (no external LLM); prohibited claims, restricted attributes and numbers outside the fact package are blocked.")}
        </p>
      )}
      {editable && (status !== "NONE" || text.trim().length >= 5) && (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <Input label={T(isID, "Catatan keputusan", "Decision note")} value={comment} onChange={setComment} placeholder={T(isID, "mis. Nada sesuai brand", "e.g. On brand")} />
          <button type="button" disabled={busy || comment.trim().length < 3 || text.trim().length < 5} onClick={() => call("review", { approve: true, comment, message: text })} className="rounded-md bg-[#16805D] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
            {status === "NONE" ? T(isID, "Setujui pesan manual", "Approve manual message") : T(isID, "Setujui pesan", "Approve message")}
          </button>
          {status !== "NONE" && <button type="button" disabled={busy || comment.trim().length < 3} onClick={() => call("review", { approve: false, comment })} className="rounded-md bg-[#B42318] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
            {T(isID, "Tolak pesan", "Reject message")}
          </button>}
        </div>
      )}
      <VersionList isID={isID} versions={campaign.message_versions} />
      {campaign.message_review_comment && <p className="mt-2 text-xs text-[#52677F]">{T(isID, "Catatan", "Note")}: {campaign.message_review_comment}</p>}
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
    </div>
  );
}

export function ResultSummary({ isID, campaignId, onNavigate }) {
  const result = useApi(`/api/workflow/experiments/${campaignId}`);
  const data = result.data;
  if (!data) return <ApiState loading={result.loading} error={result.error} retry={result.retry} />;
  const arms = Object.fromEntries((data.arms || []).map((a) => [a.arm, a]));
  const cmp = data.comparison;
  const hasNumbers = ["LIVE", "BACKTEST", "PARTIAL_DATA"].includes(data.mode);
  const note = {
    AWAITING_DATA: T(isID, `Jendela pengukuran ${data.measurement_start} s.d. ${data.measurement_end}, sedangkan data transaksi baru sampai ${data.data_available_until}. Konversi dan revenue inkremental muncul otomatis setelah transaksi baru dimuat. Untuk melihat angka saat demo, buat kampanye dengan opsi "Uji mundur".`,
      `Measurement window ${data.measurement_start} to ${data.measurement_end}; transactions end ${data.data_available_until}. Results appear once new transactions are loaded. For demo numbers, use the "Backtest" option.`),
    BACKTEST: T(isID, "Uji mundur: jendela pengukuran sebelum kampanye dibuat. Angka ini menguji apakah grup treatment dan kontrol sebanding (cek A/A), bukan dampak kampanye.",
      "Backtest: the window precedes the campaign. This checks that treatment and control are comparable (A/A check), not campaign impact."),
    PARTIAL_DATA: T(isID, "Jendela pengukuran baru sebagian tertutup data transaksi.", "The window is only partly covered by transactions."),
    LIVE: T(isID, "Treatment vs kontrol pada transaksi setelah launch.", "Treatment vs control on transactions after launch."),
  }[data.mode] || data.mode_note || data.message;
  return (
    <div className="mt-4 rounded-lg border border-[#E3E8EF] bg-[#FBFCFE] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{T(isID, "Langkah 6 · Hasil: treatment vs kontrol", "Step 6 · Results: treatment vs control")}</p>
        <span className="flex items-center gap-2"><StatusBadge value={data.mode} />
          <button type="button" onClick={() => onNavigate?.("Experiment Builder")} className="text-xs font-semibold text-[#1455A0]">{T(isID, "Detail →", "Details →")}</button></span>
      </div>
      {hasNumbers && data.arms?.length > 0 && (
        <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
          <MetricCard label={T(isID, "Konversi treatment", "Treatment conversion")} value={formatPercent(arms.TREATMENT?.conversion_rate)} note={`${formatCount(arms.TREATMENT?.converted)} / ${formatCount(arms.TREATMENT?.customers)}`} />
          <MetricCard label={T(isID, "Konversi kontrol", "Control conversion")} value={formatPercent(arms.CONTROL?.conversion_rate)} note={`${formatCount(arms.CONTROL?.converted)} / ${formatCount(arms.CONTROL?.customers)}`} />
          <MetricCard label={T(isID, "Konversi inkremental", "Incremental conversion")} value={cmp ? `${cmp.conversion_lift_pp >= 0 ? "+" : ""}${cmp.conversion_lift_pp.toFixed(1)} pp` : "—"} note={cmp ? `CI95 ${cmp.incremental_conversion_ci95_pp?.join(" s.d. ")} pp · p = ${cmp.p_value?.toFixed(3)}` : data.incremental_hidden_reason || ""} />
          <MetricCard tone="accent" label={T(isID, "Revenue inkremental", "Incremental revenue")} value={cmp ? short(cmp.incremental_revenue_estimate) : "—"} />
        </div>
      )}
      {data.measurement_label === "OBSERVED_ONLY" && <p className="mt-2 text-xs font-semibold text-[#B45309]">OBSERVED_ONLY: {data.incremental_hidden_reason}</p>}
      <p className="mt-2 text-xs text-[#718198]">{note} {T(isID, "Konversi teramati ≠ dampak; dampak hanya dari selisih terhadap kontrol. Revenue = pendapatan kotor dikurangi refund, bukan laba.", "Observed conversion ≠ impact; impact is only the difference to control. Revenue = gross minus refunds, not profit.")}</p>
    </div>
  );
}

/** Treatment/control log: who is in which arm, who was contacted, who transacted after the campaign. */
export function AudienceLog({ isID, campaignId }) {
  const [arm, setArm] = useState("");
  const [transacted, setTransacted] = useState("");
  const [page, setPage] = useState(0);
  const pageSize = 20;
  const log = useApi(`/api/workflow/campaigns/${campaignId}/audience`, {
    arm: arm || undefined,
    transacted: transacted === "" ? undefined : transacted,
    limit: pageSize,
    offset: page * pageSize,
  });
  const data = log.data || {};
  const items = data.items || [];
  const summary = data.summary || [];
  const treat = summary.find((s) => s.arm === "TREATMENT");
  const ctrl = summary.find((s) => s.arm === "CONTROL");

  async function downloadCsv() {
    const all = await getApiResponse(`/api/workflow/campaigns/${campaignId}/audience`, { limit: 5000 });
    const rowsOut = all.data?.items || [];
    const header = ["crm_customer_id", "golden_customer_id", "customer_name", "arm", "contacted", "execution_status", "transacted", "transactions", "revenue", "first_transaction"];
    const csv = [header.join(","), ...rowsOut.map((r) => header.map((h) => `"${String(r[h] ?? "").replaceAll('"', '""')}"`).join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `audience_log_${campaignId}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="mt-4 rounded-lg border border-[#E3E8EF] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold text-[#102A43]">{isID ? "Log audiens · treatment vs control" : "Audience log · treatment vs control"}</h4>
        <button type="button" onClick={downloadCsv} className="rounded-md border border-[#DCE3EC] px-3 py-1.5 text-xs font-semibold text-[#0868B2]">
          {isID ? "Unduh CSV" : "Download CSV"}
        </button>
      </div>
      <p className="mt-1 text-xs text-[#52677F]">
        {data.note} {data.random_seed != null && <>Seed <span className="font-mono">{data.random_seed}</span>{data.assigned_at ? ` · ${isID ? "dibagi" : "assigned"} ${String(data.assigned_at).slice(0, 16).replace("T", " ")}` : ""}.</>}
        {data.measurement_start && ` ${isID ? "Jendela ukur" : "Measurement window"}: ${data.measurement_start} → ${data.measurement_end}.`}
      </p>
      <ApiState loading={log.loading} error={log.error} retry={log.retry} />
      {summary.length > 0 && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {summary.map((s) => (
            <MetricCard key={s.arm} label={s.arm === "TREATMENT" ? "Treatment" : "Control"}
              value={`${formatCount(s.transacted)} / ${formatCount(s.customers)} ${isID ? "bertransaksi" : "transacted"}`}
              note={`${formatPercent(s.transacted_rate)} · ${formatCurrency(s.revenue)} · ${isID ? "dihubungi" : "contacted"} ${formatCount(s.contacted)}`} />
          ))}
        </div>
      )}
      {treat && ctrl && (
        <p className="mt-2 text-sm text-[#102A43]">
          {treat.transacted + ctrl.transacted === 0
            ? (isID ? "Belum ada transaksi di jendela ukur (data transaksi bisa belum dimuat)." : "No transactions in the measurement window yet (transaction data may not be loaded).")
            : treat.transacted_rate > ctrl.transacted_rate
            ? (isID ? `Tingkat transaksi treatment lebih tinggi ${((treat.transacted_rate - ctrl.transacted_rate) * 100).toFixed(1)} poin dibanding control.` : `Treatment transacted ${((treat.transacted_rate - ctrl.transacted_rate) * 100).toFixed(1)} pts more than control.`)
            : (isID ? "Treatment belum lebih tinggi dari control — belum ada bukti uplift." : "Treatment is not above control — no uplift evidence yet.")}
          {" "}{isID ? "Signifikansi dan CI ada di ringkasan hasil di atas." : "Significance and CI are in the result summary above."}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <SelectField label={isID ? "Arm" : "Arm"} value={arm} onChange={(v) => { setArm(v); setPage(0); }} options={[{ value: "TREATMENT", label: "Treatment" }, { value: "CONTROL", label: "Control" }]} allLabel={isID ? "Semua arm" : "All arms"} />
        <SelectField label={isID ? "Transaksi" : "Transacted"} value={transacted} onChange={(v) => { setTransacted(v); setPage(0); }} options={[{ value: "true", label: isID ? "Bertransaksi" : "Transacted" }, { value: "false", label: isID ? "Belum bertransaksi" : "Not transacted" }]} allLabel={isID ? "Semua" : "All"} />
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase text-[#5A6B80]">
            <tr>{(isID ? ["Pelanggan", "Golden ID", "Arm", "Dihubungi", "Transaksi", "Revenue", "Transaksi pertama"] : ["Customer", "Golden ID", "Arm", "Contacted", "Transactions", "Revenue", "First transaction"]).map((h) => <th key={h} className="px-3 py-2">{h}</th>)}</tr>
          </thead>
          <tbody>
            {items.map((r) => (
              <tr key={r.crm_customer_id} className="border-t border-[#E3E8EF]">
                <td className="px-3 py-1.5">{r.crm_customer_id} · {r.customer_name || "—"}</td>
                <td className="px-3 py-1.5 font-mono text-xs">{r.golden_customer_id}</td>
                <td className="px-3 py-1.5"><StatusBadge value={r.arm === "TREATMENT" ? "APPROVED" : "DRAFT"} label={r.arm} /></td>
                <td className="px-3 py-1.5">{r.contacted ? (isID ? "Ya" : "Yes") : r.arm === "CONTROL" ? (isID ? "Tidak (holdout)" : "No (holdout)") : (r.execution_status || (isID ? "Belum" : "Not yet"))}</td>
                <td className="px-3 py-1.5">{formatCount(r.transactions)}</td>
                <td className="px-3 py-1.5">{formatCurrency(r.revenue)}</td>
                <td className="px-3 py-1.5">{r.first_transaction || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.total > pageSize && (
        <div className="mt-2 flex items-center gap-2 text-xs">
          <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)} className="rounded border px-2 py-1 disabled:opacity-40">‹</button>
          <span>{page * pageSize + 1}–{Math.min((page + 1) * pageSize, data.total)} / {data.total}</span>
          <button type="button" disabled={(page + 1) * pageSize >= data.total} onClick={() => setPage(page + 1)} className="rounded border px-2 py-1 disabled:opacity-40">›</button>
        </div>
      )}
    </div>
  );
}
