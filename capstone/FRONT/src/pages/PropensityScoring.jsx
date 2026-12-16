import { ApiChart, ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice } from "../components/WorkflowUi";
import { FlowSteps } from "./CrmInsights";
import useApi from "../hooks/useApi";
import { formatCount, formatPercent } from "../utils/format";

const COLORS = { service_booking: "#16805D", retail_purchase: "#1455A0" };

export default function PropensityScoring({ language = "English", onNavigate, role = "CRM" }) {
  const isID = language === "Bahasa Indonesia";
  const data = useApi("/api/workflow/propensity");
  const payload = data.data || {};
  const models = payload.models || [];

  const buckets = {};
  models.forEach((m) => {
    (m.distribution || []).forEach((row) => {
      const label = Number(row.bucket).toFixed(1);
      buckets[label] = { ...(buckets[label] || { bucket: label }), [m.key]: row.customers };
    });
  });
  const distribution = Object.values(buckets).sort((a, b) => Number(a.bucket) - Number(b.bucket));
  const lifecycles = {};
  models.forEach((m) => (m.by_lifecycle || []).forEach((row) => {
    lifecycles[row.lifecycle_status] = { ...(lifecycles[row.lifecycle_status] || { lifecycle_status: row.lifecycle_status, customers: row.customers }), [m.key]: row.avg_score };
  }));

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="CUSTOMER INTELLIGENCE · PROPENSITY"
        title="Propensity Scoring"
        description={{
          id: "Peluang tiap pelanggan untuk booking layanan dan membeli produk dalam 30 hari ke depan, dari dua model Logistic Regression yang terdaftar di AI Governance.",
          en: "Each customer's chance to book a service and to buy a product in the next 30 days, from the two Logistic Regression models registered in AI Governance.",
        }}
      />
      {role === "Marketing" && <FlowSteps isID={isID} onNavigate={onNavigate} current="Propensity Scoring" role={role} />}
      <ApiState loading={data.loading} error={data.error} retry={data.retry} language={language} />
      {payload.available === false && <Notice tone="warn">{payload.reason || (isID ? "Data propensity belum ada di hasil.duckdb. Jalankan PERBARUI_APLIKASI.bat." : "Propensity data is not in hasil.duckdb yet.")}</Notice>}
      {payload.available && (
        <>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {models.map((m) => (
              <section key={m.key} className="rounded-xl border border-[#C7D8E8] bg-white p-5 shadow-sm">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{m.model_id} · {m.status}</p>
                <h2 className="mt-1 font-semibold text-[#011D3F]">{m.title}</h2>
                <div className="mt-3 grid grid-cols-3 gap-3">
                  <MetricCard label={isID ? "Rata-rata skor" : "Average score"} value={formatPercent(m.avg_score)} />
                  <MetricCard label={isID ? "Pelanggan diskor" : "Scored"} value={formatCount(m.scored)} note={`${formatCount(m.not_scored)} ${isID ? "tidak diskor" : "not scored"}`} />
                  <MetricCard label="ROC-AUC (test)" value={m.roc_auc == null ? "—" : Number(m.roc_auc).toFixed(3)} note={m.pr_auc == null ? "" : `PR-AUC ${Number(m.pr_auc).toFixed(3)}`} />
                </div>
                <table className="mt-3 w-full text-left text-sm">
                  <thead className="text-xs text-[#5A6B80]"><tr><th className="py-1">Band</th><th>{isID ? "Pelanggan" : "Customers"}</th><th>{isID ? "Skor minimum" : "Min score"}</th><th>{isID ? "Rata-rata" : "Average"}</th></tr></thead>
                  <tbody>
                    {(m.bands || []).map((b) => (
                      <tr key={b.band} className="border-t border-[#EEF2F6]"><td className="py-1 font-medium">{b.band}</td><td>{formatCount(b.customers)}</td><td>{formatPercent(b.min_score)}</td><td>{formatPercent(b.avg_score)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ))}
          </div>
          <p className="text-xs text-[#718198]">{payload.band_rule} {payload.note} {isID ? "Per tanggal" : "As of"} {payload.as_of_date}.</p>
          <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
            <h2 className="font-semibold text-[#102A43]">{isID ? "Distribusi skor (bucket 0,1)" : "Score distribution (0.1 buckets)"}</h2>
            <div className="mt-3">
              <ApiChart data={distribution} categoryKey="bucket" series={models.map((m) => ({ key: m.key, name: m.title, color: COLORS[m.key] }))} language={language} />
            </div>
          </section>
          <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
            <h2 className="font-semibold text-[#102A43]">{isID ? "Rata-rata skor per lifecycle" : "Average score by lifecycle"}</h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                  <tr>
                    <th className="px-3 py-2">Lifecycle</th>
                    <th className="px-3 py-2">{isID ? "Pelanggan diskor" : "Scored customers"}</th>
                    {models.map((m) => <th key={m.key} className="px-3 py-2">{m.title}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {Object.values(lifecycles).map((row) => (
                    <tr key={row.lifecycle_status} className="border-t border-[#E3E8EF]">
                      <td className="px-3 py-2">{row.lifecycle_status}</td>
                      <td className="px-3 py-2">{formatCount(row.customers)}</td>
                      {models.map((m) => <td key={m.key} className="px-3 py-2">{formatPercent(row[m.key])}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
