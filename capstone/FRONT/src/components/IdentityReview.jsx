import { useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { ApiState } from "./ApiData";
import { Notice, StatusBadge } from "./WorkflowUi";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";

const T = (isID, id, en) => (isID ? id : en);
const LABELS = {
  source_name: ["Nama (sistem sumber)", "Name (source system)"],
  source_phone: ["Telepon (sumber)", "Phone (source)"],
  source_email: ["Email (sumber)", "Email (source)"],
  full_name: ["Nama di CRM", "CRM name"],
  phone: ["Telepon di CRM", "CRM phone"],
  email: ["Email di CRM", "CRM email"],
  birth_date: ["Tanggal lahir", "Birth date"],
  gender: ["Gender", "Gender"],
  city: ["Kota", "City"],
  registration_date: ["Tanggal daftar", "Registered"],
  membership_tier: ["Tier membership", "Membership tier"],
};

/** Manual identity review for customers whose Golden ID is PENDING_REVIEW (FR-IDR-002). */
export default function IdentityReview({ language = "English", role = "CRM", onChanged }) {
  const isID = language === "Bahasa Indonesia";
  const pending = useApi("/api/governance/identity/pending");
  const [reason, setReason] = useState("");
  const [target, setTarget] = useState({});
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const canDecide = role === "CRM";
  const items = pending.data?.items || [];
  const open = items.filter((i) => i.status === "PENDING");

  async function decide(item, decision) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi(`/api/governance/identity/pending/${item.review_id}/resolve`, {
        decision, reason, target_golden_id: decision === "SAME_PERSON" ? (target[item.review_id] || item.proposed_golden_id) : null,
      });
      setNotice({ tone: "success", text: `${result.message} (${Object.entries(result.data.assignments).map(([c, g]) => `${c} → ${g}`).join(", ")})` });
      setReason("");
      pending.retry();
      onChanged?.();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  if (!pending.data && !pending.loading) return null;
  return (
    <section className="rounded-xl border-2 border-[#F5D08A] bg-[#FFFBF2] p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-[#102A43]">{T(isID, `Tinjauan identitas manual (${open.length} menunggu)`, `Manual identity review (${open.length} waiting)`)}</h2>
        <StatusBadge value={open.length ? "SUBMITTED" : "ALLOWED"} label={open.length ? "PENDING_REVIEW" : T(isID, "Semua sudah ditinjau", "All reviewed")} />
      </div>
      <p className="mt-1 text-sm text-[#52677F]">{pending.data?.rule}</p>
      <p className="mt-1 text-xs text-[#718198]">
        {T(isID,
          "Keputusan di sini dan di menu CRM → Identity Resolution tersimpan di satu tempat yang sama (dengan riwayat audit). Untuk mengubah keputusan, buka menu Identity Resolution.",
          "Decisions here and in CRM → Identity Resolution are stored in one place (with audit history). To change a decision, open Identity Resolution.")}
      </p>
      {pending.data?.contact_masked && <p className="mt-1 text-xs text-[#B45309]">{T(isID, "Telepon/email disamarkan untuk peran ini; kolom “Sama?” tetap dihitung dari data asli.", "Phone/email are masked for this role; the “Same?” column is still computed from the real values.")}</p>}
      <ApiState loading={pending.loading} error={pending.error} retry={pending.retry} language={language} />
      {items.map((item) => (
        <div key={item.review_id} className="mt-4 rounded-lg border border-[#E3E8EF] bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <span><span className="font-mono text-xs">{item.review_id}</span> · {T(isID, "skor kecocokan", "match score")} <strong>{item.match_score}</strong> ({item.match_reason}) · {T(isID, "atribut cocok", "matching")}: {item.matching_attributes}</span>
            {item.decision && <StatusBadge value="APPROVED" label={`${item.decision.decision} · ${item.decision.decided_role}`} />}
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase text-[#5A6B80]">
                <tr><th className="px-3 py-2">{T(isID, "Atribut", "Field")}</th>
                  <th className="px-3 py-2">{item.left.customer_id} · {item.left.golden_customer_id}</th>
                  <th className="px-3 py-2">{item.right.customer_id} · {item.right.golden_customer_id}</th>
                  <th className="px-3 py-2">{T(isID, "Sama?", "Same?")}</th></tr>
              </thead>
              <tbody>
                {item.comparison.map((c) => (
                  <tr key={c.field} className={`border-t border-[#E3E8EF] ${c.match ? "bg-[#F1FAF5]" : ""}`}>
                    <td className="px-3 py-1.5 text-xs font-semibold text-[#52677F]">{T(isID, ...(LABELS[c.field] || [c.field, c.field]))}</td>
                    <td className="px-3 py-1.5">{String(c.left ?? "—")}</td>
                    <td className="px-3 py-1.5">{String(c.right ?? "—")}</td>
                    <td className="px-3 py-1.5">{c.match ? <CheckCircle2 size={16} className="text-[#16805D]" /> : <XCircle size={16} className="text-[#B42318]" />}</td>
                  </tr>
                ))}
                <tr className="border-t border-[#E3E8EF]"><td className="px-3 py-1.5 text-xs font-semibold text-[#52677F]">{T(isID, "Transaksi", "Transactions")}</td>
                  <td className="px-3 py-1.5">{item.left.transactions} · {T(isID, "terakhir", "last")} {item.left.last_transaction || "—"}</td>
                  <td className="px-3 py-1.5">{item.right.transactions} · {T(isID, "terakhir", "last")} {item.right.last_transaction || "—"}</td><td /></tr>
              </tbody>
            </table>
          </div>
          {Object.entries(item.similar || {}).some(([, list]) => list.length) && (
            <div className="mt-3 text-sm">
              <p className="font-semibold text-[#102A43]">{T(isID, "Pelanggan lain yang mirip (telepon/email/nama sama)", "Other similar customers (same phone/email/name)")}</p>
              {Object.entries(item.similar).map(([cid, list]) => list.map((s) => (
                <label key={`${cid}-${s.customer_id}`} className="mt-1 flex items-center gap-2">
                  <input type="radio" name={`target-${item.review_id}`} disabled={!canDecide || item.status !== "PENDING"} checked={target[item.review_id] === s.golden_customer_id} onChange={() => setTarget((t) => ({ ...t, [item.review_id]: s.golden_customer_id }))} />
                  <span>{cid} ≈ <strong>{s.customer_id}</strong> ({s.full_name}) · {s.golden_customer_id} · {s.matches} {T(isID, "atribut sama", "matching fields")}</span>
                </label>
              )))}
            </div>
          )}
          {item.status === "PENDING" && (
            canDecide ? (
              <div className="mt-3 space-y-2">
                <label className="grid gap-1 text-xs font-semibold text-[#52677F]">{T(isID, "Alasan keputusan (wajib)", "Decision reason (required)")}
                  <input value={reason} onChange={(e) => setReason(e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal" placeholder={T(isID, "mis. nama & email berbeda, hanya nomor HP mirip", "e.g. names and emails differ")} />
                </label>
                <div className="flex flex-wrap gap-2">
                  <button type="button" disabled={busy || reason.trim().length < 5} onClick={() => decide(item, "DIFFERENT_PERSON")} className="rounded-md bg-[#16805D] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
                    {T(isID, "Beda orang → setujui & buat Golden ID baru", "Different people → approve & create new Golden IDs")}
                  </button>
                  <button type="button" disabled={busy || reason.trim().length < 5} onClick={() => decide(item, "SAME_PERSON")} className="rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
                    {T(isID, `Orang yang sama → samakan ke ${target[item.review_id] || item.proposed_golden_id}`, `Same person → link to ${target[item.review_id] || item.proposed_golden_id}`)}
                  </button>
                </div>
              </div>
            ) : <p className="mt-3 text-xs text-[#B45309]">{T(isID, "Hanya peran CRM yang boleh memutuskan.", "Only the CRM role can decide.")}</p>
          )}
        </div>
      ))}
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
    </section>
  );
}
