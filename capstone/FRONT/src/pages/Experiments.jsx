import { FlaskConical } from "lucide-react";
import { ApiChart, ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice, StatusBadge } from "../components/WorkflowUi";
import { FlowSteps } from "./CrmInsights";
import useApi from "../hooks/useApi";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";

const MODE_NOTES = {
  id: {
    AWAITING_DATA: "Belum ada transaksi di jendela pengukuran. Hasil muncul setelah data transaksi baru dimuat.",
    BACKTEST: "Jendela pengukuran dimulai sebelum kampanye dibuat, jadi angka ini hanya mengecek bahwa kedua kelompok setara (A/A check), bukan dampak kampanye.",
    PARTIAL_DATA: "Jendela pengukuran baru sebagian tercakup data transaksi.",
    LIVE: "Perbandingan treatment vs kontrol dari transaksi setelah launch.",
  },
  en: {
    AWAITING_DATA: "No transactions in the measurement window yet. Results appear when new transaction data is loaded.",
    BACKTEST: "The window starts before the campaign was created, so this only checks that the two groups are comparable (A/A check), not campaign impact.",
    PARTIAL_DATA: "The window is only partly covered by transaction data.",
    LIVE: "Treatment vs control on transactions after launch.",
  },
};

const short = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  if (Math.abs(n) >= 1e9) return `Rp ${(n / 1e9).toFixed(1)} M`;
  if (Math.abs(n) >= 1e6) return `Rp ${(n / 1e6).toFixed(1)} jt`;
  if (Math.abs(n) >= 1e3) return `Rp ${(n / 1e3).toFixed(0)} rb`;
  return formatCurrency(n);
};

const MODE_LABELS = {
  id: {
    LIVE: "Live",
    BACKTEST: "Backtest (A/A check)",
    AWAITING_DATA: "Menunggu data transaksi",
    PARTIAL_DATA: "Data sebagian",
    NOT_STARTED: "Belum launch",
    NOT_SUBMITTED: "Belum diajukan",
  },
  en: {
    LIVE: "Live",
    BACKTEST: "Backtest (A/A check)",
    AWAITING_DATA: "Awaiting transaction data",
    PARTIAL_DATA: "Partial data",
    NOT_STARTED: "Not launched",
    NOT_SUBMITTED: "Not submitted",
  },
};

function ExperimentCard({ experiment, isID }) {
  const modes = MODE_LABELS[isID ? "id" : "en"];
  const arms = Object.fromEntries((experiment.arms || []).map((arm) => [arm.arm, arm]));
  const comparison = experiment.comparison;
  const chartData = (experiment.arms || []).map((arm) => ({
    arm: arm.arm,
    conversion: arm.conversion_rate == null ? null : Number((arm.conversion_rate * 100).toFixed(2)),
  }));
  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-mono text-xs text-[#718198]">{experiment.campaign_id}</p>
          <h3 className="text-lg font-semibold text-[#102A43]">{experiment.name}</h3>
          <p className="mt-1 text-xs text-[#718198]">
            {isID ? "Jendela" : "Window"}: {experiment.measurement_start || "—"} → {experiment.measurement_end || "—"} · {isID ? "data transaksi sampai" : "transactions available until"} {experiment.data_available_until}
          </p>
          <p className="mt-1 text-xs text-[#718198]">
            {isID ? "Kontrol" : "Control"} {(experiment.control_share * 100).toFixed(0)}% · seed {experiment.random_seed} · {isID ? "Konversi = minimal 1 transaksi selesai dalam jendela pengukuran" : "Conversion = at least one completed transaction in the window"}
          </p>
        </div>
        <div className="flex gap-2">
          <StatusBadge value={experiment.status} />
          <StatusBadge value={experiment.mode} label={modes[experiment.mode] || experiment.mode} />
        </div>
      </div>
      {MODE_NOTES[isID ? "id" : "en"][experiment.mode] && <div className="mt-3"><Notice tone={experiment.mode === "LIVE" ? "success" : "warn"}>{MODE_NOTES[isID ? "id" : "en"][experiment.mode]}</Notice></div>}

      {experiment.arms?.length > 0 && (
        <div className="mt-4 grid gap-4 lg:grid-cols-[2fr_1fr]">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                <tr>
                  <th className="px-3 py-2">Arm</th>
                  <th className="px-3 py-2">{isID ? "Pelanggan" : "Customers"}</th>
                  <th className="px-3 py-2">{isID ? "Dieksekusi" : "Executed"}</th>
                  <th className="px-3 py-2">{isID ? "Konversi" : "Converted"}</th>
                  <th className="px-3 py-2">{isID ? "Konversi teramati" : "Observed conversion"}</th>
                  <th className="px-3 py-2">{isID ? "Revenue bruto / refund / neto" : "Revenue gross / refund / net"}</th>
                  <th className="px-3 py-2">{isID ? "Revenue / pelanggan" : "Revenue / customer"}</th>
                </tr>
              </thead>
              <tbody>
                {["TREATMENT", "CONTROL"].filter((name) => arms[name]).map((name) => (
                  <tr key={name} className="border-t border-[#E3E8EF]">
                    <td className="px-3 py-2"><StatusBadge value={name} /></td>
                    <td className="px-3 py-2">{formatCount(arms[name].customers)}</td>
                    <td className="px-3 py-2">{formatCount(arms[name].executed)}</td>
                    <td className="px-3 py-2">{formatCount(arms[name].converted)}</td>
                    <td className="px-3 py-2">{formatPercent(arms[name].conversion_rate)}</td>
                    <td className="px-3 py-2">{short(arms[name].revenue_gross)} / {short(arms[name].revenue_adjustment)} / {short(arms[name].revenue)}</td>
                    <td className="px-3 py-2">{short(arms[name].revenue_per_customer)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {experiment.measurement_label === "OBSERVED_ONLY" && (
              <div className="mt-3"><Notice tone="warn">OBSERVED_ONLY — {experiment.incremental_hidden_reason}</Notice></div>
            )}
            {comparison && (
              <div className="mt-3 grid grid-cols-2 gap-3">
                <MetricCard label={isID ? "Konversi inkremental (dampak)" : "Incremental conversion (impact)"} value={`${comparison.conversion_lift_pp.toFixed(2)} pp`} note={`CI95 ${comparison.incremental_conversion_ci95_pp?.join(isID ? " s.d. " : " to ")} pp`} />
                <MetricCard label={isID ? "Lift revenue/pelanggan" : "Revenue/customer lift"} value={short(comparison.revenue_per_customer_lift)} />
                <MetricCard label={isID ? "Estimasi revenue inkremental" : "Incremental revenue est."} value={short(comparison.incremental_revenue_estimate)} />
                <MetricCard
                  label="p-value (z-test)"
                  value={comparison.p_value == null ? "—" : comparison.p_value.toFixed(4)}
                  note={comparison.significant_at_5pct ? (isID ? "Signifikan pada 5%" : "Significant at 5%") : (isID ? "Tidak signifikan pada 5%" : "Not significant at 5%")}
                />
              </div>
            )}
          </div>
          <ApiChart data={chartData} categoryKey="arm" series={[{ key: "conversion", name: "Conversion %", color: "#1455A0" }]} valueFormatter={(v) => `${v}%`} />
        </div>
      )}
      {experiment.balance && experiment.arms?.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer font-semibold text-[#1455A0]">{isID ? "Laporan keseimbangan grup (tier CLV, lifecycle, channel)" : "Arm balance report (CLV tier, lifecycle, channel)"}</summary>
          <div className="mt-2 grid gap-3 lg:grid-cols-3">
            {Object.entries(experiment.balance).map(([key, list]) => (
              <table key={key} className="w-full text-left text-xs">
                <thead className="bg-[#F7F9FC] font-semibold uppercase text-[#5A6B80]"><tr><th className="px-2 py-1">{key}</th><th className="px-2 py-1">Treatment</th><th className="px-2 py-1">Control</th></tr></thead>
                <tbody>
                  {list.map((r) => (
                    <tr key={r.value} className="border-t border-[#E3E8EF]">
                      <td className="px-2 py-1">{r.value}</td>
                      <td className="px-2 py-1">{r.TREATMENT ? formatPercent(r.TREATMENT.share) : "—"}</td>
                      <td className="px-2 py-1">{r.CONTROL ? formatPercent(r.CONTROL.share) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ))}
          </div>
          <p className="mt-2 text-xs text-[#718198]">{isID ? "Proporsi yang mirip di kedua grup menunjukkan pengacakan berjalan baik." : "Similar shares in both arms show the randomisation worked."}</p>
        </details>
      )}
    </article>
  );
}

export default function Experiments({ language = "English", onNavigate, role = "Marketing" }) {
  const isID = language === "Bahasa Indonesia";
  const data = useApi("/api/workflow/experiments");
  const all = data.data?.items || [];
  const items = all.filter((item) => ["LAUNCHED", "COMPLETED"].includes(item.status));
  const waiting = all.filter((item) => !["LAUNCHED", "COMPLETED"].includes(item.status));
  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="MARKETING · EXPERIMENTATION"
        title={isID ? "Eksperimen Treatment vs Kontrol" : "Treatment vs Control Experiments"}
        description={{
          id: "Bandingkan pelanggan yang menerima kampanye (treatment) dengan yang tidak (kontrol).",
          en: "Compare customers who received the campaign (treatment) with those who did not (control).",
        }}
      />
      <FlowSteps isID={isID} onNavigate={onNavigate} current={role === "Marketing" ? "Experiment Builder" : "Experiment Results"} role={role} />
      <ApiState loading={data.loading} error={data.error} retry={data.retry} empty={false} language={language} />
      {items.map((experiment) => (
        <ExperimentCard key={experiment.campaign_id} experiment={experiment} isID={isID} />
      ))}
      {waiting.length > 0 && (
        <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
          <h2 className="font-semibold text-[#102A43]">{isID ? "Belum di-launch" : "Not launched yet"}</h2>
          <ul className="mt-2 space-y-1.5 text-sm text-[#52677F]">
            {waiting.map((item) => (
              <li key={item.campaign_id} className="flex flex-wrap items-center gap-2">
                <StatusBadge value={item.status} /> {item.name} · {isID ? "kontrol" : "control"} {(item.control_share * 100).toFixed(0)}%
              </li>
            ))}
          </ul>
          <button type="button" onClick={() => onNavigate?.("Campaign Approval")} className="mt-3 text-sm font-semibold text-[#1455A0]">{isID ? "Lanjutkan di Persetujuan Kampanye →" : "Continue in Campaign Approval →"}</button>
        </section>
      )}
      {data.data && !all.length && (
        <p className="flex items-center gap-2 text-sm text-[#718198]">
          <FlaskConical size={16} />
          {isID ? "Buat kampanye dengan porsi kontrol di halaman Persetujuan Kampanye." : "Create a campaign with a control share on the Campaign Approval page."}
        </p>
      )}
    </div>
  );
}
