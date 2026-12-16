import { useState } from "react";
import { ApiState } from "./ApiData";
import { StatusBadge } from "./WorkflowUi";
import useApi from "../hooks/useApi";
import { getApiResponse } from "../services/api";
import { formatPercent } from "../utils/format";

const T = (isID, id, en) => (isID ? id : en);

/** Churn prediction with reason codes (FR-CHN-002) and the 'why did this happen' trace (FR-PCA-003). */
export default function CustomerTrace({ customerId, language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const prediction = useApi(`/api/governance/customers/${encodeURIComponent(customerId)}/prediction`);
  const [purpose, setPurpose] = useState("CUSTOMER_SERVICE");
  const [trace, setTrace] = useState(null);
  const [error, setError] = useState(null);
  const p = prediction.data;

  async function loadTrace() {
    setError(null);
    try {
      const result = await getApiResponse(`/api/governance/customers/${encodeURIComponent(customerId)}/trace`, { purpose });
      setTrace(result.data);
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h2 className="font-semibold text-[#102A43]">{T(isID, "Prediksi churn & alasan", "Churn prediction & reasons")}</h2>
      <ApiState loading={prediction.loading} error={prediction.error} retry={prediction.retry} language={language} />
      {p && p.status === "NOT_SCORED" && <p className="mt-2 text-sm text-[#52677F]">NOT_SCORED — {p.reason}</p>}
      {p && p.score != null && (
        <div className="mt-2 space-y-2 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-2xl font-semibold text-[#102A43]">{formatPercent(p.score)}</span>
            <StatusBadge value={p.band === "LOW" ? "ALLOWED" : p.band === "MEDIUM" ? "SUBMITTED" : "BLOCKED"} label={p.band} />
            <StatusBadge value={p.validity === "VALID" ? "ALLOWED" : "BLOCKED"} label={p.validity} />
          </div>
          <ol className="list-decimal space-y-1 pl-5">
            {p.reason_codes.map((r) => <li key={r.feature}>{r.text}</li>)}
          </ol>
          <p className="text-xs text-[#718198]">
            {T(isID, "Model", "Model")} {p.model_version} ({p.model_status}) · {T(isID, "tanggal prediksi", "prediction date")} {p.prediction_date} · {T(isID, "berlaku sampai", "valid until")} {p.valid_until} · {p.definition}
          </p>
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-end gap-2 border-t border-[#E3E8EF] pt-3">
        <label className="grid gap-1 text-xs font-semibold text-[#52677F]">
          {T(isID, "Tujuan akses (dicatat)", "Access purpose (logged)")}
          <select value={purpose} onChange={(e) => setPurpose(e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal">
            {["CUSTOMER_SERVICE", "CAMPAIGN_REVIEW", "RETENTION_ANALYSIS", "AUDIT", "IDENTITY_REVIEW"].map((o) => <option key={o}>{o}</option>)}
          </select>
        </label>
        <button type="button" onClick={loadTrace} className="rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white">
          {T(isID, "Kenapa ini terjadi? (telusuri keputusan)", "Why did this happen? (trace)")}
        </button>
      </div>
      {error && <p className="mt-2 text-sm text-[#B42318]">{error}</p>}
      {trace && (
        <ol className="mt-3 space-y-2">
          {trace.steps.map((s) => (
            <li key={s.step} className="rounded-md border border-[#E3E8EF] p-3">
              <p className="text-sm font-semibold text-[#102A43]">{s.step}</p>
              <p className="text-sm text-[#52677F]">{s.summary}</p>
              <details className="mt-1 text-xs"><summary className="cursor-pointer text-[#1455A0]">Detail</summary>
                <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap rounded bg-[#F7F9FC] p-2">{JSON.stringify(s.detail, null, 2)}</pre>
              </details>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
