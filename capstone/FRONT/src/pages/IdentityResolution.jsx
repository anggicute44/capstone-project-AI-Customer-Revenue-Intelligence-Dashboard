import { useState } from "react";
import { ArrowLeft, ArrowRight, Fingerprint, ShieldCheck } from "lucide-react";
import { ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import useApi from "../hooks/useApi";
import { postApi, reviewIdentityConflict } from "../services/api";
import { formatCount } from "../utils/format";
import IdentityResolutionFrd from "../components/IdentityResolutionFrd";

const PAGE_SIZE = 10;

function MetricCard({ label, value, note }) {
  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
        {label}
      </p>
      <p className="mt-2 text-2xl font-semibold text-[#102A43]">{value}</p>
      <p className="mt-1 text-xs leading-5 text-[#8290A1]">{note}</p>
    </article>
  );
}

function ConflictReview({ conflict, language, onReviewed }) {
  const isID = language === "Bahasa Indonesia";
  const [decision, setDecision] = useState("unable_to_determine");
  const [reason, setReason] = useState("");
  const [requestId, setRequestId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function submitReview(event) {
    event.preventDefault();
    const normalizedReason = reason.trim();
    if (normalizedReason.length < 10) {
      setError(
        isID
          ? "Alasan review minimal 10 karakter."
          : "The review reason must contain at least 10 characters.",
      );
      return;
    }

    let activeRequestId = requestId;
    if (!activeRequestId) {
      if (typeof globalThis.crypto?.randomUUID !== "function") {
        setError(
          isID
            ? "Browser tidak mendukung ID permintaan aman untuk review."
            : "This browser cannot create a secure review request ID.",
        );
        return;
      }
      activeRequestId = globalThis.crypto.randomUUID();
      setRequestId(activeRequestId);
    }

    setSubmitting(true);
    setError("");
    setSuccess("");
    try {
      await reviewIdentityConflict({
        request_id: activeRequestId,
        source_system: conflict.source_system,
        source_id: conflict.source_id,
        decision,
        reason: normalizedReason,
      });
      setRequestId("");
      setSuccess(
        isID
          ? "Keputusan tersimpan di audit; pemetaan dan analitik tidak diubah."
          : "Decision recorded in the audit; mappings and analytics were not changed.",
      );
      onReviewed();
    } catch (reviewError) {
      setError(
        reviewError instanceof Error
          ? reviewError.message
          : isID
            ? "Review gagal disimpan."
            : "The review could not be saved.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-[#102A43]">
            {conflict.source_system} · {conflict.source_id}
          </h3>
          <p className="mt-1 text-xs text-[#718198]">
            {isID ? "ID pelanggan terkait" : "Linked customer IDs"}:{" "}
            {conflict.customer_ids.join(", ")}
          </p>
          <p className="mt-1 text-xs text-[#718198]">
            {isID ? "Jumlah baris sumber" : "Source rows"}:{" "}
            {formatCount(conflict.source_rows)}
          </p>
        </div>
        {conflict.latest_review ? (
          <span className="rounded-full bg-[#E8F5EF] px-2.5 py-1 text-xs font-semibold text-[#16805D]">
            {isID ? "Sudah ditinjau" : "Reviewed"} ·{" "}
            {conflict.latest_review.decision}
          </span>
        ) : (
          <span className="rounded-full bg-[#FFF3E8] px-2.5 py-1 text-xs font-semibold text-[#B45309]">
            {isID ? "Perlu tinjauan" : "Needs review"}
          </span>
        )}
      </div>
      {conflict.latest_review && (
        <p className="mt-2 text-xs leading-5 text-[#718198]">
          {isID ? "Tinjauan terakhir" : "Latest review"}:{" "}
          {conflict.latest_review.created_at} — {conflict.latest_review.reason}
        </p>
      )}
      <form onSubmit={submitReview} className="mt-4 grid gap-3">
        <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
          {isID ? "Keputusan review" : "Review decision"}
          <select
            value={decision}
            onChange={(event) => {
              setDecision(event.target.value);
              setRequestId("");
            }}
            className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]"
          >
            <option value="confirmed_same_customer">
              {isID ? "Terkonfirmasi pelanggan yang sama" : "Confirmed same customer"}
            </option>
            <option value="confirmed_distinct_customers">
              {isID ? "Terkonfirmasi pelanggan berbeda" : "Confirmed distinct customers"}
            </option>
            <option value="source_key_reused">
              {isID ? "ID sumber digunakan ulang" : "Source key was reused"}
            </option>
            <option value="unable_to_determine">
              {isID ? "Belum dapat ditentukan" : "Unable to determine"}
            </option>
          </select>
        </label>
        <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
          {isID ? "Alasan / bukti review" : "Review rationale / evidence"}
          <textarea
            required
            minLength={10}
            maxLength={1000}
            value={reason}
            onChange={(event) => {
              setReason(event.target.value);
              setRequestId("");
            }}
            className="min-h-20 rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]"
            placeholder={
              isID
                ? "Catat dasar review, jangan masukkan data kontak."
                : "Record the review basis; do not enter contact data."
            }
          />
        </label>
        {error && <p role="alert" className="text-sm text-[#B42318]">{error}</p>}
        {success && <p role="status" className="text-sm text-[#16805D]">{success}</p>}
        <button
          type="submit"
          disabled={submitting || reason.trim().length < 10}
          className="justify-self-start rounded-md bg-[#1455A0] px-4 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting
            ? isID ? "Menyimpan..." : "Saving..."
            : isID ? "Catat keputusan review" : "Record review decision"}
        </button>
      </form>
    </article>
  );
}

function TeamQueueItem({ item, isID, onDone }) {
  const [decision, setDecision] = useState("KEEP_SEPARATE");
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState(null);
  async function submit(event) {
    event.preventDefault();
    try {
      const result = await postApi(`/api/workflow/identity-queue/${item.review_id}`, { decision, reason: reason.trim() });
      setMessage({ ok: true, text: result.message });
      setReason("");
      onDone();
    } catch (error) {
      setMessage({ ok: false, text: error.message });
    }
  }
  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="text-sm text-[#52677F]">
          <p className="font-semibold text-[#102A43]">{item.review_id} · {isID ? "skor" : "score"} {item.match_score} · {item.match_reason}</p>
          <p className="mt-1">{item.candidate_customer_id} ({item.candidate_name}, {item.candidate_phone}) ↔ {item.other_customer_id} ({item.other_name}, {item.other_phone})</p>
          <p className="mt-1 text-xs">{isID ? "Atribut cocok" : "Matching attributes"}: {item.matching_attributes} · {item.created_at}</p>
        </div>
        <span className="rounded-full bg-[#FFF3E8] px-2.5 py-1 text-xs font-semibold text-[#B45309]">
          {item.latest_decision ? item.latest_decision.decision : item.status}
        </span>
      </div>
      <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-2">
        <select value={decision} onChange={(e) => setDecision(e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm">
          <option value="MERGE_APPROVED">{isID ? "Setujui merge" : "Approve merge"}</option>
          <option value="KEEP_SEPARATE">{isID ? "Tetap terpisah" : "Keep separate"}</option>
          <option value="NEEDS_MORE_EVIDENCE">{isID ? "Perlu bukti tambahan" : "Needs more evidence"}</option>
        </select>
        <input value={reason} onChange={(e) => setReason(e.target.value)} minLength={5} required placeholder={isID ? "Alasan" : "Reason"} className="min-w-60 flex-1 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
        <button type="submit" disabled={reason.trim().length < 5} className="rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
          {isID ? "Catat keputusan" : "Record decision"}
        </button>
      </form>
      {message && <p className={`mt-2 text-sm ${message.ok ? "text-[#16805D]" : "text-[#B42318]"}`}>{message.text}</p>}
    </article>
  );
}

function LegacyIdentityResolution({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [search, setSearch] = useState("");
  const [profileOffset, setProfileOffset] = useState(0);
  const [reviewOffset, setReviewOffset] = useState(0);
  const data = useApi("/api/crm/identity-resolution", {
    search,
    limit: PAGE_SIZE,
    offset: profileOffset,
    review_limit: PAGE_SIZE,
    review_offset: reviewOffset,
  });
  const payload = data.data || {};
  const summary = payload.summary || {};
  const profiles = payload.golden_profiles || {};
  const reviews = payload.review_queue || {};
  const team = payload.team_resolution;
  const resolved = summary.golden_id_source === "golden_customers.csv";

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="CRM · IDENTITY GOVERNANCE"
        title={isID ? "Resolusi Identitas" : "Identity Resolution"}
        description={
          resolved
            ? {
                id: "Golden Customer ID (GLD) berasal dari hasil identity resolution tim: record CRM, POS, APP, dan ECOM ditautkan secara deterministik (customer_id, telepon, email) dan probabilistik. Kandidat dengan skor rendah masuk antrean review CRM dan tidak digabung otomatis.",
                en: "Golden Customer IDs (GLD) come from the team identity-resolution output: CRM, POS, APP, and ECOM records are linked deterministically (customer_id, phone, email) and probabilistically. Low-score candidates go to the CRM review queue and are not merged automatically.",
              }
            : {
                id: "Golden Customer ID sementara dibuat satu-ke-satu dari customer_id yang ada. Konflik identitas ditinjau CRM; tidak ada auto-match, merge, atau perubahan pada DuckDB.",
                en: "Provisional Golden Customer IDs are assigned one-to-one from existing customer_id values. CRM reviews identity conflicts; no auto-match, merge, or DuckDB mutation occurs.",
              }
        }
      />
      <ApiState
        loading={data.loading}
        error={data.error}
        retry={data.retry}
        language={language}
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label={resolved ? (isID ? "Golden Customer (GLD)" : "Golden Customers (GLD)") : isID ? "Golden ID sementara" : "Provisional Golden IDs"}
          value={summary.golden_profiles == null ? "—" : formatCount(summary.golden_profiles)}
          note={
            resolved
              ? `${formatCount(summary.resolved_profiles)} ${isID ? "resolved" : "resolved"} · ${formatCount(summary.pending_profiles)} ${isID ? "menunggu review" : "pending review"}`
              : isID ? "Satu per customer_id; belum menggabungkan record." : "One per customer_id; records are not merged."
          }
        />
        <MetricCard
          label={isID ? "Identitas sumber" : "Source identities"}
          value={summary.source_identity_rows == null ? "—" : formatCount(summary.source_identity_rows)}
          note={isID ? `${formatCount(summary.source_systems)} sistem sumber` : `${formatCount(summary.source_systems)} source systems`}
        />
        <MetricCard
          label={isID ? "Konflik key sumber" : "Source-key conflicts"}
          value={summary.conflicting_source_keys == null ? "—" : formatCount(summary.conflicting_source_keys)}
          note={isID ? "Key yang terhubung ke beberapa customer_id." : "Keys linked to multiple customer_id values."}
        />
        <MetricCard
          label={isID ? "Kontak duplikat" : "Duplicate contacts"}
          value={
            summary.duplicate_email_groups == null || summary.duplicate_phone_groups == null
              ? "—"
              : `${formatCount(summary.duplicate_email_groups)} / ${formatCount(summary.duplicate_phone_groups)}`
          }
          note={isID ? "Grup email / telepon; tidak dipakai untuk matching." : "Email / phone groups; not used for matching."}
        />
      </div>
      {team && (
        <section className="space-y-4">
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
              <h2 className="font-semibold text-[#102A43]">{isID ? "Hasil penautan record sumber" : "Source record linking"}</h2>
              <table className="mt-3 w-full text-left text-sm">
                <thead className="text-xs uppercase text-[#5A6B80]"><tr><th className="py-2">Status</th><th>{isID ? "Metode" : "Method"}</th><th>Records</th><th>{isID ? "Rata-rata confidence" : "Avg. confidence"}</th></tr></thead>
                <tbody>
                  {team.link_status.map((row) => (
                    <tr key={`${row.resolution_status}-${row.match_method}`} className="border-t border-[#E3E8EF]">
                      <td className="py-2">{row.resolution_status}</td><td>{row.match_method}</td><td>{formatCount(row.records)}</td><td>{row.avg_confidence ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
              <h2 className="font-semibold text-[#102A43]">{isID ? "Per sistem sumber" : "By source system"}</h2>
              <table className="mt-3 w-full text-left text-sm">
                <thead className="text-xs uppercase text-[#5A6B80]"><tr><th className="py-2">{isID ? "Sistem" : "System"}</th><th>Records</th><th>Linked</th></tr></thead>
                <tbody>
                  {team.by_source_system.map((row) => (
                    <tr key={row.source_system} className="border-t border-[#E3E8EF]">
                      <td className="py-2">{row.source_system}</td><td>{formatCount(row.records)}</td><td>{formatCount(row.linked)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <h2 className="text-lg font-semibold text-[#102A43]">{isID ? "Antrean review kandidat merge" : "Merge-candidate review queue"}</h2>
          {team.pending_review_queue.map((item) => (
            <TeamQueueItem key={item.review_id} item={item} isID={isID} onDone={data.retry} />
          ))}
        </section>
      )}
      <section className="flex items-start gap-3 rounded-xl border border-[#F1D6A8] bg-[#FFF8EF] p-4">
        <ShieldCheck size={19} className="mt-0.5 shrink-0 text-[#B45309]" />
        <p className="text-sm leading-6 text-[#87521A]">
          {isID
            ? "Keputusan review hanya masuk ke audit SQLite persisten. Keputusan tidak mengubah link Golden ID, menggabungkan profil, atau memengaruhi analytics; konflik tetap terlihat sampai kebijakan sumber kanonis disetujui."
            : "Review decisions are recorded only in the persistent SQLite audit store. They do not change Golden ID links, merge profiles, or affect analytics; conflicts remain visible until a canonical-source policy is approved."}
        </p>
      </section>
      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Fingerprint size={19} className="text-[#1455A0]" />
            <h2 className="font-semibold text-[#102A43]">
              {isID ? "Golden Customer ID" : "Golden Customer IDs"}
            </h2>
          </div>
          <input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setProfileOffset(0);
            }}
            placeholder={isID ? "Cari customer_id..." : "Search customer_id..."}
            className="w-full max-w-xs rounded-md border border-[#DCE3EC] px-3 py-2.5 text-sm"
          />
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>
                <th className="px-4 py-3">{isID ? "Golden Customer ID" : "Golden Customer ID"}</th>
                <th className="px-4 py-3">customer_id</th>
                <th className="px-4 py-3">{isID ? "Status" : "Status"}</th>
                <th className="px-4 py-3">{isID ? "Identitas sumber" : "Source identities"}</th>
                <th className="px-4 py-3">{isID ? "Sistem sumber" : "Source systems"}</th>
              </tr>
            </thead>
            <tbody>
              {(profiles.items || []).map((profile) => (
                <tr key={profile.golden_customer_id} className="border-t border-[#E3E8EF]">
                  <td className="px-4 py-3 font-mono text-xs text-[#173D68]">{profile.golden_customer_id}</td>
                  <td className="px-4 py-3 font-mono text-xs">{profile.customer_id}</td>
                  <td className="px-4 py-3">{profile.identity_status === "PROVISIONAL" ? (isID ? "Sementara" : "Provisional") : profile.identity_status}</td>
                  <td className="px-4 py-3">{formatCount(profile.source_identity_count ?? profile.linked_source_records)}</td>
                  <td className="px-4 py-3">{formatCount(profile.source_system_count ?? profile.linked_customer_count)}</td>
                </tr>
              ))}
              {data.data && !data.loading && !(profiles.items || []).length && (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-[#8290A1]">
                    {isID ? "Tidak ada profil untuk pencarian ini." : "No profiles match this search."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="mt-4 flex items-center justify-between gap-3 text-xs text-[#718198]">
          <span>
            {profiles.total == null ? "—" : formatCount(profiles.total)}{" "}
            {isID ? "profil" : "profiles"}
          </span>
          <div className="flex gap-2">
            <button type="button" disabled={profileOffset === 0 || data.loading} onClick={() => setProfileOffset((value) => Math.max(0, value - PAGE_SIZE))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label={isID ? "Halaman sebelumnya" : "Previous page"}>
              <ArrowLeft size={15} />
            </button>
            <button type="button" disabled={profiles.total == null || profileOffset + PAGE_SIZE >= profiles.total || data.loading} onClick={() => setProfileOffset((value) => value + PAGE_SIZE)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label={isID ? "Halaman berikutnya" : "Next page"}>
              <ArrowRight size={15} />
            </button>
          </div>
        </div>
      </section>
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-[#102A43]">
              {isID ? "Antrean Konflik Identitas" : "Identity Conflict Review Queue"}
            </h2>
            <p className="mt-1 text-sm text-[#718198]">
              {isID
                ? "Review hanya dapat dicatat oleh role CRM dan tidak mengeksekusi merge."
                : "Only the CRM role can record reviews; review does not execute a merge."}
            </p>
          </div>
          <div className="flex gap-2">
            <button type="button" disabled={reviewOffset === 0 || data.loading} onClick={() => setReviewOffset((value) => Math.max(0, value - PAGE_SIZE))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label={isID ? "Konflik sebelumnya" : "Previous conflicts"}>
              <ArrowLeft size={15} />
            </button>
            <button type="button" disabled={reviews.total == null || reviewOffset + PAGE_SIZE >= reviews.total || data.loading} onClick={() => setReviewOffset((value) => value + PAGE_SIZE)} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40" aria-label={isID ? "Konflik berikutnya" : "Next conflicts"}>
              <ArrowRight size={15} />
            </button>
          </div>
        </div>
        {(reviews.items || []).map((conflict) => (
          <ConflictReview
            key={`${conflict.source_system}:${conflict.source_id}`}
            conflict={conflict}
            language={language}
            onReviewed={data.retry}
          />
        ))}
        {data.data && !data.loading && !(reviews.items || []).length && (
          <p className="rounded-lg border border-dashed border-[#DCE3EC] bg-white px-4 py-6 text-center text-sm text-[#8290A1]">
            {isID ? "Tidak ada konflik untuk ditinjau." : "There are no conflicts to review."}
          </p>
        )}
      </section>
    </div>
  );
}

// Uses the FRD identity tables (identity_resolution, source_links, review queue) when
// hasil.duckdb has them; otherwise falls back to the earlier page.
export default function IdentityResolution({ language = "English" }) {
  const probe = useApi("/api/crm/identity-resolution/frd", { status: "OPEN", limit: 1, offset: 0 });
  if (probe.data?.available) return <IdentityResolutionFrd language={language} />;
  if (probe.data && probe.data.available === false) return <LegacyIdentityResolution language={language} />;
  return <ApiState loading={probe.loading || !probe.error} error={probe.error} retry={probe.retry} language={language} />;
}
