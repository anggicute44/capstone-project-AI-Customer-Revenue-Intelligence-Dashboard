import RescorePanel from "../components/RescorePanel";
import { ApiChart, ApiState } from "../components/ApiData";
import useApi from "../hooks/useApi";
import { formatCount, formatCurrency } from "../utils/format";

function unavailable(language) {
  return language === "Bahasa Indonesia" ? "Data Tidak Tersedia" : "Data Not Available";
}

function ValueCard({ label, value, note, language }) {
  return (
    <div className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
      <p className="mt-2 break-words text-lg font-semibold text-[#011D3F]">
        {value ?? unavailable(language)}
      </p>
      {note && <p className="mt-2 text-xs leading-5 text-[#718198]">{note}</p>}
    </div>
  );
}

function Section({ title, children, status }) {
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold text-[#011D3F]">{title}</h2>
        {status && (
          <span className="rounded-full bg-[#EDF4FA] px-3 py-1 text-xs font-semibold text-[#1455A0]">
            {status}
          </span>
        )}
      </div>
      <div className="mt-4">{children}</div>
    </section>
  );
}

export default function CustomerIntelligence({ goldenCustomerId, language = "English", role, onRescored }) {
  const isID = language === "Bahasa Indonesia";
  const request = useApi(
    `/api/crm/customers/by-golden-id/${encodeURIComponent(goldenCustomerId)}/intelligence`,
  );
  const data = request.data || {};
  const rfm = data.rfm || {};
  const segment = data.customer_segment || {};
  const lifecycle = data.lifecycle || {};
  const churn = data.churn || {};
  const clv = data.clv || {};
  const nba = data.nba_decision || {};
  const propensity = data.propensity || {};
  const consistency = data.consistency || {};

  const rfmChartData = [
    { dimension: "Recency", quintile: rfm.recency_quintile },
    { dimension: "Frequency", quintile: rfm.frequency_quintile },
    { dimension: "Monetary", quintile: rfm.monetary_quintile },
  ].filter((item) => item.quintile != null);

  return (
    <div className="space-y-5">
      <ApiState
        loading={request.loading}
        error={request.error}
        retry={request.retry}
        language={language}
      />
      {request.data && (
        <>
          <RescorePanel
            goldenCustomerId={goldenCustomerId}
            rescore={data.rescore}
            status={data.rescore_status}
            linkedIds={data.linked_customer_ids || []}
            role={role}
            language={language}
            onDone={() => { request.retry(); onRescored?.(); }}
          />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <ValueCard
              label={isID ? "Titik Pemotongan Observasi" : "Observation Cutoff"}
              value={data.observation_cutoff || unavailable(language)}
              note={isID ? "Tanggal maksimum transaksi sumber, bukan tanggal hari ini." : "Latest source transaction date, not today's date."}
              language={language}
            />
            <ValueCard
              label="Recency"
              value={rfm.recency == null ? unavailable(language) : `${formatCount(rfm.recency)} ${isID ? "hari" : "days"}`}
              note={isID ? "Jarak ke transaksi selesai terakhir." : "Distance from the latest completed transaction."}
              language={language}
            />
            <ValueCard
              label="Frequency"
              value={rfm.frequency == null ? unavailable(language) : formatCount(rfm.frequency)}
              note={isID ? "Jumlah header transaksi selesai unik." : "Distinct completed transaction headers."}
              language={language}
            />
            <ValueCard
              label="Monetary"
              value={rfm.monetary == null ? unavailable(language) : formatCurrency(rfm.monetary)}
              note={isID ? "Jumlah final_amount transaksi selesai." : "Sum of completed transaction final_amount."}
              language={language}
            />
          </div>

          <Section
            title="RFM Analysis"
            status="VERIFIED / DESCRIPTIVE"
          >
            <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <ValueCard
                  label="Recency Quintile"
                  value={rfm.recency_quintile == null ? unavailable(language) : `Q${rfm.recency_quintile}`}
                  note="NTILE 5; recency ranked descending."
                  language={language}
                />
                <ValueCard
                  label="Frequency Quintile"
                  value={rfm.frequency_quintile == null ? unavailable(language) : `Q${rfm.frequency_quintile}`}
                  note="NTILE 5; frequency ranked ascending."
                  language={language}
                />
                <ValueCard
                  label="Monetary Quintile"
                  value={rfm.monetary_quintile == null ? unavailable(language) : `Q${rfm.monetary_quintile}`}
                  note="NTILE 5; monetary ranked ascending."
                  language={language}
                />
              </div>
              <div>
                <ApiChart
                  data={rfmChartData}
                  categoryKey="dimension"
                  series={[{ key: "quintile", name: "Quintile", color: "#1455A0" }]}
                  language={language}
                  valueFormatter={(value) => `Q${value}`}
                  emptyMessage={unavailable(language)}
                />
              </div>
            </div>
            <p className="mt-4 text-sm leading-6 text-[#52677F]">
              {isID
                ? `Skor deskriptif RFM: ${rfm.descriptive_rfm_score ?? unavailable(language)}. Skor ini berasal dari penjumlahan tiga NTILE 5 dan bukan segmen bisnis tervalidasi.`
                : `Descriptive RFM score: ${rfm.descriptive_rfm_score ?? unavailable(language)}. This is the sum of three NTILE 5 ranks, not a validated business segment.`}
            </p>
          </Section>

          <Section
            title={isID ? "Segmen & Siklus Hidup" : "Segment & Lifecycle"}
            status={lifecycle.status === "AVAILABLE" ? "AVAILABLE" : isID ? "Keputusan Bisnis Diperlukan" : "Needs Business Decision"}
          >
            {lifecycle.status === "AVAILABLE" ? (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <ValueCard label={isID ? "Segmen lifecycle" : "Lifecycle segment"} value={lifecycle.stage} note={lifecycle.source} language={language} />
                <ValueCard label="RFM code (R-F-M)" value={rfm.rfm_code ?? unavailable(language)} note={rfm.rfm_total_score != null ? `${isID ? "Total skor" : "Total score"} ${rfm.rfm_total_score} · ${rfm.team_source}` : undefined} language={language} />
                <ValueCard label="CLV tier" value={clv.customer_value_tier ?? unavailable(language)} note={clv.tier_source} language={language} />
                <ValueCard label={isID ? "CLV (model tim)" : "CLV (team model)"} value={clv.team_clv == null ? unavailable(language) : formatCurrency(clv.team_clv)} language={language} />
              </div>
            ) : (
              <p className="text-sm leading-6 text-[#52677F]">{segment.reason} {lifecycle.reason}</p>
            )}
          </Section>

          <Section title="Propensity Scores" status={propensity.status || "MISSING"}>
            {propensity.status === "AVAILABLE" ? (
              <>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <ValueCard label={isID ? "Pembelian ulang" : "Repeat buy"} value={propensity.repeat_buy == null ? unavailable(language) : `${(propensity.repeat_buy * 100).toFixed(1)}%${propensity.retail_band ? ` · ${propensity.retail_band}` : ""}`} language={language} />
                  {propensity.service_booking != null ? (
                    <ValueCard label={isID ? "Booking layanan 30 hari" : "Service booking 30d"} value={`${(propensity.service_booking * 100).toFixed(1)}% · ${propensity.service_band}`} language={language} />
                  ) : (
                    <>
                      <ValueCard label="Winback" value={propensity.winback == null ? unavailable(language) : `${(propensity.winback * 100).toFixed(0)}%`} language={language} />
                      <ValueCard label={isID ? "Nilai tinggi" : "High value"} value={propensity.high_value == null ? unavailable(language) : `${(propensity.high_value * 100).toFixed(0)}%`} language={language} />
                    </>
                  )}
                </div>
                <p className="mt-3 text-xs text-[#718198]">{propensity.model_version} · as of {String(propensity.as_of_date)} · {propensity.reason}</p>
              </>
            ) : (
              <p className="text-sm text-[#52677F]">{propensity.reason}</p>
            )}
          </Section>

          <Section
            title={isID ? "Keputusan Next-Best-Action" : "Next-Best-Action Decision"}
            status={nba.status || "MISSING"}
          >
            <p className="mb-4 text-sm leading-6 text-[#52677F]">
              {isID
                ? "Ini adalah output keputusan tindakan terpilih dari NBA Decisions v2, bukan output propensity/prediksi model, bukan approval, dan bukan bukti tindakan telah dieksekusi."
                : "This is the selected-action output from NBA Decisions v2, not a propensity/model prediction, approval, or evidence that an action was executed."}
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <ValueCard label="Selected Action" value={nba.selected_action || unavailable(language)} language={language} />
              <ValueCard label="Reason Code" value={nba.reason_code || unavailable(language)} language={language} />
              <ValueCard label="Expected Value" value={nba.expected_value == null ? unavailable(language) : nba.expected_value === -1 ? "-1 (sentinel; excluded)" : formatCurrency(nba.expected_value)} note={nba.expected_value === -1 ? (isID ? "Sentinel sumber, bukan actual revenue." : "Source sentinel, not actual revenue.") : (isID ? "Nilai ekspektasi bukan pendapatan aktual." : "Expected value is not actual revenue.")} language={language} />
              <ValueCard label="Recommended Channel" value={nba.recommended_channel || unavailable(language)} note={isID ? "Kanal rekomendasi bukan bukti consent." : "A recommended channel does not establish consent."} language={language} />
              <ValueCard label="Contact Frequency 30D" value={nba.contact_frequency_30d == null ? unavailable(language) : formatCount(nba.contact_frequency_30d)} note={isID ? "Nilai input keputusan; bukan izin kontak." : "Decision input; not contact authorization."} language={language} />
              <ValueCard label="Lifecycle Status" value={nba.lifecycle_status || unavailable(language)} language={language} />
              <ValueCard label="CLV Tier" value={nba.clv_tier || unavailable(language)} language={language} />
              <ValueCard label="Decision Version" value={nba.decision_version || unavailable(language)} language={language} />
              <ValueCard label="Decision Timestamp / As-of Date" value={nba.decision_timestamp || nba.as_of_date || unavailable(language)} note={isID ? "Tidak tersedia pada sumber CSV." : "Not present in the source CSV."} language={language} />
            </div>
            {nba.reason_detail && (
              <div className="mt-4 rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4 text-sm leading-6 text-[#284A6B]">
                <p className="font-semibold">{isID ? "Alasan sumber" : "Source decision rationale"}</p>
                <p className="mt-1">{nba.reason_explanation || nba.reason}</p>
                <p className="mt-1">{nba.reason_detail}</p>
              </div>
            )}
          </Section>

          <Section
            title={isID ? "Prediksi Churn" : "Churn Prediction"}
            status="VERIFIED COMPLETE"
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <ValueCard
                label={isID ? "Probabilitas Churn" : "Churn Probability"}
                value={churn.probability == null ? unavailable(language) : `${(Number(churn.probability) * 100).toFixed(2)}%`}
                note={isID ? "Output tersimpan, bukan skor buatan." : "Stored output, not a synthesized score."}
                language={language}
              />
              <ValueCard
                label={isID ? "Kelas Churn Tersimpan" : "Stored Churn Class"}
                value={churn.stored_class == null ? unavailable(language) : String(churn.stored_class)}
                note={isID ? "0/1 mengikuti tabel sumber." : "0/1 follows the source table."}
                language={language}
              />
              <ValueCard
                label={isID ? "Klasifikasi Risiko" : "Risk Classification"}
                value={churn.risk_classification || unavailable(language)}
                note={churn.risk_classification
                  ? (isID ? "Band tetap: <0,3 LOW · <0,5 MEDIUM · <0,7 HIGH · selebihnya VERY_HIGH." : "Fixed bands from the churn model.")
                  : (isID ? "Tidak ada risk band atau threshold yang disetujui." : "No approved risk band or threshold exists.")}
                language={language}
              />
              <ValueCard
                label={isID ? "Versi / Status Model" : "Model Version / Status"}
                value={churn.model_status}
                note={isID ? "Tanggal prediksi dan versi model tidak ada di sumber." : "Prediction date and model version are absent from the source."}
                language={language}
              />
            </div>
            <p className="mt-4 text-sm leading-6 text-[#87521A]">
              {isID
                ? "Explainability dan faktor penyebab churn tidak tersedia. Kelas dan probabilitas ditampilkan sebagai output model tersimpan."
                : "Churn explainability and contributing factors are unavailable. The class and probability are shown only as stored model outputs."}
            </p>
          </Section>

          <Section
            title={isID ? "Nilai Seumur Hidup Pelanggan" : "Customer Lifetime Value"}
            status="VERIFIED COMPLETE"
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <ValueCard
                label={isID ? "Historical Spending" : "Historical Customer Value"}
                value={clv.historical_spending == null ? unavailable(language) : formatCurrency(clv.historical_spending)}
                note={isID ? "Berasal dari final_amount transaksi selesai." : "Source: final_amount of completed transactions."}
                language={language}
              />
              <ValueCard
                label={isID ? "CLV Tersimpan" : "Stored / Predicted CLV"}
                value={clv.stored_clv == null ? unavailable(language) : formatCurrency(clv.stored_clv)}
                note={isID ? "Tidak dihitung ulang dan tidak disamakan dengan historical spending." : "Not recalculated and distinct from historical spending."}
                language={language}
              />
              <ValueCard
                label={isID ? "Tanggal Perhitungan" : "Calculation Date"}
                value={unavailable(language)}
                note={isID ? "Tidak ada kolom tanggal perhitungan." : "No calculation-date field exists."}
                language={language}
              />
              <ValueCard
                label={isID ? "Versi Model / Nilai Tier" : "Model Version / Value Tier"}
                value={unavailable(language)}
                note={isID ? "Metadata model dan tier pelanggan tidak tersedia." : "Model metadata and customer value tier are unavailable."}
                language={language}
              />
            </div>
          </Section>

          <Section
            title={isID ? "Riwayat Customer Intelligence" : "Customer Intelligence History"}
            status="MISSING"
          >
            <p className="text-sm leading-6 text-[#52677F]">
              {isID
                ? "Tidak ada tabel histori dengan tanggal untuk RFM, segmen, lifecycle, churn, atau CLV."
                : "No dated history table is available for RFM, segment, lifecycle, churn or CLV."}
            </p>
          </Section>

          <Section
            title={isID ? "Validasi Konsistensi Sumber" : "Source Consistency Validation"}
            status="VERIFIED"
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <ValueCard label={isID ? "Pelanggan RFM aktual" : "Customers with actual RFM"} value={formatCount(consistency.customers_with_actual_rfm)} language={language} />
              <ValueCard label={isID ? "Pelanggan feature tersimpan" : "Customers with stored features"} value={formatCount(consistency.customers_with_stored_features)} language={language} />
              <ValueCard label={isID ? "Prediksi churn tersimpan" : "Stored churn predictions"} value={formatCount(consistency.customers_with_churn_predictions)} language={language} />
              <ValueCard label={isID ? "CLV tersimpan" : "Stored CLV rows"} value={formatCount(consistency.customers_with_stored_clv)} language={language} />
              <ValueCard label={isID ? "Mismatch RFM" : "RFM mismatches"} value={formatCount(consistency.rfm_mismatches)} language={language} />
              <ValueCard label={isID ? "Mismatch kelas churn" : "Churn class mismatches"} value={formatCount(consistency.churn_class_mismatches)} language={language} />
            </div>
          </Section>
        </>
      )}
    </div>
  );
}
