import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { postApi } from "../services/api";
import { formatCurrency } from "../utils/format";

const pct = (value) => (value == null ? null : `${(Number(value) * 100).toFixed(1)}%`);

function Cell({ label, value, note }) {
  return (
    <div className="rounded-lg border border-[#E3E8EF] bg-[#FBFCFE] p-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
      <p className="mt-1 text-sm font-semibold text-[#011D3F]">{value ?? "—"}</p>
      {note && <p className="mt-1 text-xs text-[#718198]">{note}</p>}
    </div>
  );
}

/**
 * Model scores for one Golden ID, recomputed from the combined history of every linked
 * CRM ID with the stored models (no retraining). CRM users can run it again with the button.
 */
export default function RescorePanel({ goldenCustomerId, rescore, status, linkedIds = [], role, language, onDone }) {
  const isID = language === "Bahasa Indonesia";
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const canRun = role === "CRM";
  const state = status?.status || (rescore ? "RESCORED" : "PIPELINE");

  async function run() {
    setRunning(true);
    setError("");
    try {
      await postApi(`/api/crm/customers/by-golden-id/${encodeURIComponent(goldenCustomerId)}/rescore`);
      onDone?.();
    } catch (exc) {
      setError(exc.message || (isID ? "Skor ulang gagal." : "Rescore failed."));
    } finally {
      setRunning(false);
    }
  }

  if (state === "PIPELINE" && !rescore) return null;

  const churn = rescore?.churn || {};
  const clv = rescore?.clv || {};
  const nba = rescore?.nba || {};
  return (
    <section id="customer-rescore" className="rounded-xl border border-[#C7D8E8] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold text-[#011D3F]">
            {isID ? "Skor Model per Golden ID" : "Model Scores per Golden ID"}
          </h2>
          <p className="mt-1 text-sm text-[#52677F]">
            {rescore
              ? (isID
                ? `Dihitung dari riwayat gabungan ${rescore.crm_customer_ids.join(" + ")} dengan model tersimpan (tanpa training ulang), per tanggal prediksi ${rescore.prediction_date}. Terakhir: ${rescore.rescored_at.slice(0, 16).replace("T", " ")} UTC (${rescore.trigger === "MANUAL_BUTTON" ? "tombol Skor ulang" : "otomatis setelah keputusan review"}).`
                : `Computed from the combined history of ${rescore.crm_customer_ids.join(" + ")} with the stored models (no retraining), as of ${rescore.prediction_date}. Last run ${rescore.rescored_at.slice(0, 16).replace("T", " ")} UTC.`)
              : (isID
                ? `Golden ID ini menggabungkan ${linkedIds.join(" + ")}, tetapi skornya belum dihitung ulang. Nilai lain di halaman ini masih milik ID utama.`
                : `This Golden ID combines ${linkedIds.join(" + ")}, but it has not been rescored yet.`)}
          </p>
        </div>
        {canRun ? (
          <button
            type="button"
            onClick={run}
            disabled={running || status?.can_rescore === false}
            className="inline-flex items-center gap-2 rounded-lg bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
          >
            <RefreshCw size={16} className={running ? "animate-spin" : ""} />
            {running ? (isID ? "Menghitung…" : "Scoring…") : (isID ? "Skor ulang" : "Rescore")}
          </button>
        ) : (
          <span className="text-xs text-[#718198]">{isID ? "Skor ulang hanya oleh role CRM." : "Only the CRM role can rescore."}</span>
        )}
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-[#B42318]">{error}</p>}
      {status?.can_rescore === false && (
        <p className="mt-3 text-sm text-[#87521A]">
          {isID ? "hasil.duckdb belum memuat model (model_artifacts). Jalankan PERBARUI_APLIKASI.bat." : "hasil.duckdb has no model_artifacts yet."}
        </p>
      )}
      {rescore && (
        <>
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Cell
              label={isID ? "Risiko churn" : "Churn risk"}
              value={churn.score == null ? (isID ? "Tidak diskor" : "Not scored") : `${pct(churn.score)} · ${churn.band}`}
              note={churn.not_scored_reason || churn.model_version}
            />
            <Cell
              label="CLV"
              value={clv.clv_total == null ? (isID ? "Tidak ada transaksi" : "No transactions") : formatCurrency(clv.clv_total)}
              note={clv.value_tier ? `${clv.value_tier} · ${isID ? "historis" : "historical"} ${formatCurrency(clv.historical_value)} + ${isID ? "12 bln" : "12m"} ${formatCurrency(clv.forward_value)}` : undefined}
            />
            <Cell label="RFM" value={rescore.rfm.rfm_code ? `${rescore.rfm.rfm_code} · ${rescore.rfm.rfm_segment}` : rescore.rfm.rfm_segment} note={rescore.rfm.rfm_status} />
            <Cell label="Lifecycle" value={rescore.lifecycle.lifecycle_stage} note={`${isID ? "Label halaman lain" : "Label on other pages"}: ${rescore.lifecycle.lifecycle_stage === "ACTIVE" && ["Champions", "Loyal"].includes(rescore.rfm.rfm_segment) ? "Loyal Customers" : ({ NEW: "New Customers", ACTIVE: "Active Customers", AT_RISK: "At Risk Customers", LAPSED: "Dormant Customers", REACTIVATED: "Reactivated Customers" })[rescore.lifecycle.lifecycle_stage] || rescore.lifecycle.lifecycle_stage} · ${rescore.lifecycle.stage_reason}`} />
            <Cell
              label={isID ? "Peluang beli produk 30 hari" : "Product purchase 30d"}
              value={rescore.retail_purchase.score == null ? (isID ? "Tidak diskor" : "Not scored") : `${pct(rescore.retail_purchase.score)} · ${rescore.retail_purchase.band}`}
            />
            <Cell
              label={isID ? "Peluang booking layanan 30 hari" : "Service booking 30d"}
              value={rescore.svc_booking.score == null ? (isID ? "Tidak diskor" : "Not scored") : `${pct(rescore.svc_booking.score)} · ${rescore.svc_booking.band}`}
            />
            <Cell
              label="Next Best Action"
              value={nba.selected_action_id === "NO_ACTION" ? `NO_ACTION (${nba.no_action_reason})` : `${nba.selected_action_id} via ${nba.channel}`}
              note={nba.expected_value != null ? `EV ${formatCurrency(nba.expected_value)}` : undefined}
            />
            <Cell
              label={isID ? "Consent (opt-out menang)" : "Consent (opt-out wins)"}
              value={Object.entries(nba.consent_opt_out_wins || {}).filter(([, ok]) => ok).map(([ch]) => ch).join(", ") || (isID ? "Tidak ada" : "None")}
            />
          </div>
          {churn.reasons?.length > 0 && (
            <div className="mt-4 text-sm text-[#284A6B]">
              <p className="font-semibold">{isID ? "Faktor churn terbesar (dari koefisien model)" : "Top churn factors (model coefficients)"}</p>
              <ul className="mt-1 list-disc pl-5">
                {churn.reasons.map((reason) => <li key={reason}>{reason}</li>)}
              </ul>
            </div>
          )}
          <p className="mt-3 rounded-lg bg-[#EDF4FA] p-3 text-sm leading-6 text-[#284A6B]">{nba.rationale}</p>
          <p className="mt-2 text-xs text-[#8290A1]">
            {Object.entries(rescore.model_versions || {}).map(([name, version]) => `${name}: ${version}`).join(" · ")}
          </p>
        </>
      )}
    </section>
  );
}
