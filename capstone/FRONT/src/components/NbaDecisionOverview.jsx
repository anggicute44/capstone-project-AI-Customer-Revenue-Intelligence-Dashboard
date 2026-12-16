import { useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  CircleDollarSign,
  HeartPulse,
  ShieldCheck,
  Users,
} from "lucide-react";
import { ApiChart, ApiState } from "./ApiData";
import useApi from "../hooks/useApi";
import { formatCount, formatCurrency } from "../utils/format";

const EMPTY_VALUE = "Data Not Available";
const INPUT_CLASS =
  "w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm text-[#52677F]";
const ACTION_ORDER = [
  "NO_ACTION",
  "CROSS_SELL",
  "UPSELL",
  "RETENTION_OUTREACH",
  "COMPLAINT_RESOLUTION",
];
const ACTION_COLORS = {
  NO_ACTION: "#8290A1",
  CROSS_SELL: "#16805D",
  UPSELL: "#1455A0",
  RETENTION_OUTREACH: "#D98A20",
  COMPLAINT_RESOLUTION: "#B45309",
};
const REASON_INTERPRETATIONS = {
  SELECTED_CROSS_SELL: "Cross-sell is the selected action.",
  SELECTED_UPSELL: "Upsell is the selected action.",
  SELECTED_RETENTION_OUTREACH: "Retention outreach is the selected action.",
  BELOW_MIN_EV: "No action: expected value is below the source minimum; -1 is a sentinel.",
  FREQ_CAP_MONTHLY_REACHED: "No action: the source decision says the monthly contact cap was reached.",
  CONSENT_BLOCKED: "No action: the source decision says consent blocked the action.",
  OPEN_SEVERE_COMPLAINT: "Complaint resolution is service handling; do not send a retention campaign.",
};

function MetricCards({ data, loading, language }) {
  const isID = language === "Bahasa Indonesia";
  const metrics = [
    ["Total Evaluated Customers", data?.total_evaluated_customers, Users],
    ["No Action Customers", data?.no_action_customers, ShieldCheck],
    ["Cross-sell Recommendations", data?.cross_sell_recommendations, ArrowUpRight],
    ["Upsell Recommendations", data?.upsell_recommendations, ArrowUpRight],
    ["Retention Outreach Recommendations", data?.retention_outreach_recommendations, HeartPulse],
    ["Complaint Resolution Actions", data?.complaint_resolution_actions, AlertTriangle],
  ];
  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {metrics.map(([label, value, Icon]) => (
        <article key={label} className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <p className="text-xs font-semibold tracking-wider text-[#5A6B80]">{label}</p>
            <Icon size={19} className="shrink-0 text-[#0868B2]" />
          </div>
          <p className="mt-5 text-lg font-semibold text-[#011D3F]">
            {loading ? (isID ? "Memuat..." : "Loading...") : value == null ? EMPTY_VALUE : formatCount(value)}
          </p>
        </article>
      ))}
    </section>
  );
}

function DistributionTable({ title, rows, valueLabel, language }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h3 className="font-semibold text-[#011D3F]">{title}</h3>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[360px] text-left text-sm">
          <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
            <tr>
              <th className="px-3 py-2">{valueLabel}</th>
              <th className="px-3 py-2 text-right">{isID ? "Pelanggan" : "Customers"}</th>
            </tr>
          </thead>
          <tbody>
            {(rows || []).map((row) => (
              <tr key={row.value} className="border-t border-[#E3E8EF]">
                <td className="px-3 py-2">{row.value}</td>
                <td className="px-3 py-2 text-right tabular-nums">{formatCount(row.customers)}</td>
              </tr>
            ))}
            {!rows?.length && (
              <tr><td colSpan={2} className="px-3 py-5 text-center text-[#8290A1]">{EMPTY_VALUE}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ChartPanel({ title, description, rows, language, valueFormatter = formatCount }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h3 className="font-semibold text-[#011D3F]">{title}</h3>
      <p className="mt-1 text-xs leading-5 text-[#8290A1]">{description}</p>
      <div className="mt-3">
        <ApiChart
          data={rows || []}
          categoryKey="value"
          series={[{
            key: "customers",
            name: isID ? "Pelanggan" : "Customers",
            color: "#1455A0",
          }]}
          language={language}
          valueFormatter={valueFormatter}
          emptyMessage={EMPTY_VALUE}
        />
      </div>
    </section>
  );
}

function FilterSelect({ label, value, options, onChange, language }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)} className={INPUT_CLASS}>
        <option value="">{language === "Bahasa Indonesia" ? "Semua" : "All"}</option>
        {(options || []).map((option) => (
          <option key={String(option)} value={String(option)}>{option}</option>
        ))}
      </select>
    </label>
  );
}

function DecisionDetail({ decision, language, onOpenCustomer360, onOpenComplaintManagement }) {
  const isID = language === "Bahasa Indonesia";
  if (!decision) {
    return (
      <section className="rounded-xl border border-dashed border-[#DCE3EC] bg-white p-5 text-sm text-[#8290A1]">
        {isID ? "Pilih keputusan pada tabel untuk melihat Decision Detail." : "Select a decision in the table to view Decision Detail."}
      </section>
    );
  }
  const complaintRestriction = decision.complaint_restriction;
  const valueLabel = decision.expected_value === -1
    ? (isID ? "-1 adalah sentinel, tidak dijumlahkan" : "-1 sentinel; excluded from totals")
    : decision.selected_action === "COMPLAINT_RESOLUTION"
      ? (isID ? "0 — tindakan layanan, bukan nilai komersial" : "0 — service action, not commercial value")
      : formatCurrency(decision.expected_value);

  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-[#011D3F]">Decision Detail</h3>
          <p className="mt-1 text-sm text-[#52677F]">{decision.golden_customer_id}</p>
        </div>
        {decision.crm_golden_customer_id && (
          <button
            type="button"
            onClick={() => onOpenCustomer360?.(decision.crm_golden_customer_id)}
            className="rounded-md bg-[#1455A0] px-3 py-2 text-sm font-semibold text-white hover:bg-[#0D417D]"
          >
            {isID ? "Buka Customer 360" : "Open Customer 360"}
          </button>
        )}
      </div>
      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {[
          ["Lifecycle Status", decision.lifecycle_status],
          ["CLV Tier", decision.clv_tier],
          ["Contact Frequency 30D", formatCount(decision.contact_frequency_30d)],
          ["Contact Source", decision.contact_source],
          ["Selected Action", decision.selected_action],
          ["Reason Code", decision.reason_code],
          ["Reason Detail", decision.reason_detail],
          ["Expected Value", valueLabel],
          ["Recommended Channel", decision.recommended_channel],
          ["Channel Consent Snapshot", decision.channel_consent_status],
          ["Decision Version", decision.decision_version],
          ["Decision Timestamp", decision.decision_timestamp || (isID ? "Tidak tersedia di CSV" : "Not present in CSV")],
          ["As-of Date", decision.as_of_date || (isID ? "Tidak tersedia di CSV" : "Not present in CSV")],
        ].map(([label, value]) => (
          <div key={label} className="rounded-lg bg-[#F7F9FC] p-3">
            <p className="text-xs font-semibold text-[#718198]">{label}</p>
            <p className="mt-1 break-words text-sm text-[#172033]">{value ?? EMPTY_VALUE}</p>
          </div>
        ))}
      </div>
      <div className="mt-4 rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4 text-sm leading-6 text-[#284A6B]">
        <p className="font-semibold">{isID ? "Penjelasan keputusan" : "Why this decision was selected"}</p>
        <p className="mt-1">{decision.reason_explanation}</p>
        <p className="mt-2">{isID ? "Detail sumber:" : "Source detail:"} {decision.reason_detail}</p>
      </div>
      <div className="mt-3 rounded-lg border border-[#F1D6A8] bg-[#FFF8EF] p-4 text-sm leading-6 text-[#87521A]">
        {isID
          ? `Kanal rekomendasi bukan bukti consent. Snapshot consent kanal ini: ${decision.channel_consent_status}. Contact policy tidak tersedia; frekuensi 0 juga bukan izin kontak.`
          : `A recommended channel is not proof of consent. Recorded channel consent: ${decision.channel_consent_status}. Contact policy is unavailable; a frequency of 0 is not contact authorization.`}
        <p className="mt-1">{decision.contact_policy_reason}</p>
      </div>
      {complaintRestriction && (
        <div role="alert" className="mt-3 rounded-lg border border-[#E7B5B5] bg-[#FFF1F1] p-4 text-sm leading-6 text-[#8F2424]">
          <p className="font-semibold">{isID ? "Pembatasan keluhan aktif" : "Complaint restriction active"}</p>
          <p className="mt-1">{decision.complaint_restriction_reason}</p>
          <p className="mt-1">
            {isID ? "ID keluhan yang terpetakan saat ini:" : "Currently mapped complaint IDs:"}{" "}
            {decision.complaint_ids.length ? decision.complaint_ids.join(", ") : (isID ? "Tidak tersedia" : "Not available")}
          </p>
          <button
            type="button"
            onClick={onOpenComplaintManagement}
            className="mt-3 rounded-md border border-[#B44242] px-3 py-2 font-semibold text-[#8F2424] hover:bg-[#FFE4E4]"
          >
            {isID ? "Buka Complaint Management" : "Open Complaint Management"}
          </button>
        </div>
      )}
      <DecisionHistoryAndTracking
        decision={decision}
        language={language}
      />
    </section>
  );
}

function DecisionHistoryAndTracking({ decision, language }) {
  const isID = language === "Bahasa Indonesia";
  const history = useApi(
    `/api/crm/nba/history/${encodeURIComponent(decision.golden_customer_id)}`,
  );
  const tracking = useApi(
    `/api/crm/nba/decisions/${encodeURIComponent(decision.decision_id)}/tracking`,
  );
  const historyItems = history.data?.items || [];
  const trackingData = tracking.data;
  return (
    <section className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2">
      <div className="rounded-lg border border-[#E3E8EF] p-4">
        <h4 className="font-semibold text-[#011D3F]">{isID ? "Decision History" : "Decision History"}</h4>
        <ApiState loading={history.loading} error={history.error} retry={history.retry} language={language} />
        <div className="mt-3 space-y-2">
          {historyItems.map((item) => (
            <div key={item.decision_id} className="rounded-md bg-[#F7F9FC] p-3 text-xs">
              <p className="font-semibold text-[#172033]">{item.decision_version} · {item.selected_action} · {item.reason_code}</p>
              <p className="mt-1 text-[#52677F]">
                {isID ? "Timestamp keputusan" : "Decision timestamp"}: {item.decision_timestamp || (isID ? "Tidak tersedia" : "Not available")} ·
                {" "}{isID ? "As-of" : "As-of"}: {item.as_of_date || (isID ? "Tidak tersedia" : "Not available")}
              </p>
              <p className="mt-1 text-[#718198]">{item.source_reference} · SHA-256 {item.source_sha256}</p>
            </div>
          ))}
          {!history.loading && !history.error && !historyItems.length && (
            <p className="text-sm text-[#8290A1]">{isID ? "Riwayat keputusan tidak tersedia." : "Decision history is not available."}</p>
          )}
        </div>
      </div>
      <div className="rounded-lg border border-[#E3E8EF] p-4">
        <h4 className="font-semibold text-[#011D3F]">{isID ? "Execution & Outcome Tracking" : "Execution & Outcome Tracking"}</h4>
        <ApiState loading={tracking.loading} error={tracking.error} retry={tracking.retry} language={language} />
        {trackingData && (
          <div className="mt-3 space-y-3 text-sm">
            <div className="rounded-md bg-[#F7F9FC] p-3">
              <p className="font-semibold text-[#172033]">{isID ? "Eksekusi aktual" : "Actual execution records"} · {trackingData.execution_status}</p>
              {trackingData.executions.length
                ? trackingData.executions.map((item) => (
                    <p key={item.execution_id} className="mt-1 text-[#52677F]">
                      {item.execution_status} · {item.execution_channel || EMPTY_VALUE} · {item.execution_timestamp || EMPTY_VALUE} · {item.executed_by || EMPTY_VALUE}
                    </p>
                  ))
                : <p className="mt-1 text-[#718198]">{isID ? "Tidak ada eksekusi tercatat; selected action bukan bukti eksekusi." : "No execution is recorded; selected action is not proof of execution."}</p>}
            </div>
            <div className="rounded-md bg-[#F7F9FC] p-3">
              <p className="font-semibold text-[#172033]">{isID ? "Outcome aktual" : "Actual outcome records"} · {trackingData.outcome_status}</p>
              {trackingData.outcomes.length
                ? trackingData.outcomes.map((item) => (
                    <p key={item.outcome_id} className="mt-1 text-[#52677F]">
                      {item.outcome_status} · {item.outcome_timestamp || EMPTY_VALUE} · {item.related_transaction_id || EMPTY_VALUE} · {item.actual_revenue == null ? EMPTY_VALUE : formatCurrency(item.actual_revenue)}
                    </p>
                  ))
                : <p className="mt-1 text-[#718198]">{isID ? "Tidak ada outcome aktual tercatat; expected value bukan revenue." : "No actual outcome is recorded; expected value is not revenue."}</p>}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export default function NbaDecisionOverview({
  language = "English",
  onOpenCustomer360,
  onOpenComplaintManagement,
}) {
  const isID = language === "Bahasa Indonesia";
  const [filters, setFilters] = useState({
    lifecycle_status: "",
    clv_tier: "",
    selected_action: "",
    reason_code: "",
    recommended_channel: "",
    contact_frequency_30d: "",
  });
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selectedDecision, setSelectedDecision] = useState(null);
  const limit = 25;
  const overview = useApi("/api/crm/nba/overview");
  const decisions = useApi("/api/crm/nba/decisions", {
    ...filters,
    search: search || undefined,
    limit,
    offset,
  });
  const data = overview.data;
  const decisionData = decisions.data;
  const metrics = data?.metrics;
  const validExpectedValue = metrics?.total_expected_value;
  const updateFilter = (key, value) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setOffset(0);
    setSelectedDecision(null);
  };
  const evChartRows = (data?.expected_value_analysis || [])
    .filter((row) => ["CROSS_SELL", "UPSELL", "RETENTION_OUTREACH"].includes(row.selected_action))
    .map((row) => ({
      value: row.selected_action,
      customers: row.valid_commercial_expected_value || 0,
    }));
  const reasonChartRows = (data?.reason_distribution || []).map((row) => ({
    value: row.value,
    customers: row.customers,
  }));
  const channelChartRows = (data?.recommended_channel_distribution || []).map((row) => ({
    value: row.value,
    customers: row.customers,
  }));
  const actionChartRows = (data?.selected_action_distribution || []).map((row) => ({
    value: row.value,
    customers: row.customers,
  }));
  const selectedTotal = Number(decisionData?.total || 0);
  const totalPages = Math.max(1, Math.ceil(selectedTotal / limit));

  return (
    <section className="space-y-5">
      <div className="rounded-lg border border-[#F1D6A8] bg-[#FFF8EF] p-4 text-sm leading-6 text-[#87521A]">
        {isID
          ? "Keputusan NBA adalah output seleksi tindakan, bukan propensity, approval, atau bukti eksekusi. Jangan mengirim campaign dari rekomendasi ini. Consent, kanal, keluhan, dan contact policy harus dibaca terpisah."
          : "NBA decisions are selected-action outputs, not propensity, approval, or evidence of execution. Do not send campaigns from this recommendation. Consent, channel, complaints, and contact policy are evaluated separately."}
      </div>
      <ApiState loading={overview.loading} error={overview.error} retry={overview.retry} language={language} />
      {data && !data.available && (
        <div role="status" className="rounded-lg border border-dashed border-[#DCE3EC] bg-white p-4 text-sm text-[#52677F]">
          {data.reason || (isID ? "Tabel keputusan NBA belum tersedia." : "NBA decision table is not available.")}
        </div>
      )}
      {data?.available && (
        <>
          <MetricCards data={metrics} loading={overview.loading} language={language} />
          <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="font-semibold text-[#011D3F]">{isID ? "Expected Value Kandidat Aksi Valid" : "Expected Value for Valid Action Candidates"}</h3>
                <p className="mt-1 text-xs leading-5 text-[#8290A1]">
                  {isID
                    ? "Jumlah hanya untuk CROSS_SELL, UPSELL, dan RETENTION_OUTREACH dengan expected_value >= 0. Nilai -1 adalah sentinel; complaint resolution (aksi layanan) dan NO_ACTION tidak dijumlahkan."
                    : "Sum includes only CROSS_SELL, UPSELL, and RETENTION_OUTREACH with expected_value >= 0. -1 is a sentinel; complaint resolution (service action) and NO_ACTION are excluded."}
                </p>
              </div>
              <CircleDollarSign size={20} className="shrink-0 text-[#0868B2]" />
            </div>
            <p className="mt-4 text-xl font-semibold text-[#011D3F]">
              {validExpectedValue == null ? EMPTY_VALUE : formatCurrency(validExpectedValue)}
              <span className="ml-2 text-sm font-normal text-[#718198]">
                ({formatCount(metrics.valid_expected_value_candidates)} {isID ? "kandidat" : "candidates"})
              </span>
            </p>
          </section>
          <section className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <ChartPanel
              title={isID ? "Selected Action Distribution" : "Selected Action Distribution"}
              description={isID ? "Keputusan aktual dari sumber; tidak dihitung ulang." : "Source decisions; no rules are recalculated."}
              rows={actionChartRows.map((row) => ({ ...row, fill: ACTION_COLORS[row.value] }))}
              language={language}
            />
            <DistributionTable
              title={isID ? "Detail Distribusi Tindakan" : "Selected Action Detail"}
              rows={data.selected_action_distribution}
              valueLabel={isID ? "Tindakan Terpilih" : "Selected Action"}
              language={language}
            />
            <ChartPanel
              title={isID ? "Expected Value Analysis" : "Expected Value Analysis"}
              description={isID ? "Total per tindakan komersial valid; sentinel dan tindakan layanan tidak disertakan." : "Valid commercial-action totals; sentinels and service actions are excluded."}
              rows={evChartRows}
              language={language}
              valueFormatter={formatCurrency}
            />
            <ChartPanel
              title={isID ? "Decision Reason Distribution" : "Decision Reason Distribution"}
              description={isID ? "Reason code sumber dipertahankan apa adanya." : "Source reason codes are preserved as supplied."}
              rows={reasonChartRows}
              language={language}
            />
            <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
              <h3 className="font-semibold text-[#011D3F]">{isID ? "Analisis Alasan Keputusan" : "Decision Reason Analysis"}</h3>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[600px] text-left text-sm">
                  <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                    <tr><th className="px-3 py-2">Reason Code</th><th className="px-3 py-2 text-right">{isID ? "Pelanggan" : "Customers"}</th><th className="px-3 py-2">{isID ? "Makna" : "Meaning"}</th></tr>
                  </thead>
                  <tbody>
                    {(data.reason_distribution || []).map((row) => (
                      <tr key={row.value} className="border-t border-[#E3E8EF]">
                        <td className="px-3 py-2">{row.value}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatCount(row.customers)}</td>
                        <td className="px-3 py-2">{REASON_INTERPRETATIONS[row.value] || EMPTY_VALUE}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
              <h3 className="font-semibold text-[#011D3F]">{isID ? "Definisi Expected Value" : "Expected Value Definitions"}</h3>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-sm">
                  <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                    <tr><th className="px-3 py-2">Selected Action</th><th className="px-3 py-2 text-right">Customers</th><th className="px-3 py-2 text-right">EV = -1</th><th className="px-3 py-2 text-right">EV = 0</th><th className="px-3 py-2 text-right">EV &gt; 0</th><th className="px-3 py-2 text-right">Valid Commercial EV</th></tr>
                  </thead>
                  <tbody>
                    {(data.expected_value_analysis || []).map((row) => (
                      <tr key={row.selected_action} className="border-t border-[#E3E8EF]">
                        <td className="px-3 py-2">{row.selected_action}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatCount(row.customers)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatCount(row.sentinel_minus_one)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatCount(row.zero_value)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatCount(row.positive_value)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{row.valid_commercial_expected_value == null ? "—" : formatCurrency(row.valid_commercial_expected_value)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-xs leading-5 text-[#718198]">
                {isID
                  ? "EV -1 adalah sentinel dan dikecualikan. EV 0 ditampilkan apa adanya, tidak menambah total. Complaint resolution adalah tindakan layanan, bukan kandidat nilai komersial."
                  : "EV -1 is a sentinel and excluded. EV 0 is shown as supplied and adds zero to totals. Complaint resolution is service handling, not a commercial-value candidate."}
              </p>
            </section>
            <ChartPanel
              title={isID ? "Recommended Channel Distribution" : "Recommended Channel Distribution"}
              description={isID ? "Kanal rekomendasi bukan persetujuan consent." : "Recommended channel does not establish consent."}
              rows={channelChartRows}
              language={language}
            />
          </section>
          <section className="space-y-3 rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
            <h3 className="font-semibold text-[#011D3F]">{isID ? "Filter keputusan" : "Decision Filters"}</h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <FilterSelect label="Lifecycle Status" value={filters.lifecycle_status} options={data.filters.lifecycle_status} onChange={(value) => updateFilter("lifecycle_status", value)} language={language} />
              <FilterSelect label="CLV Tier" value={filters.clv_tier} options={data.filters.clv_tier} onChange={(value) => updateFilter("clv_tier", value)} language={language} />
              <FilterSelect label="Selected Action" value={filters.selected_action} options={ACTION_ORDER} onChange={(value) => updateFilter("selected_action", value)} language={language} />
              <FilterSelect label="Reason Code" value={filters.reason_code} options={data.filters.reason_code} onChange={(value) => updateFilter("reason_code", value)} language={language} />
              <FilterSelect label="Recommended Channel" value={filters.recommended_channel} options={data.filters.recommended_channel} onChange={(value) => updateFilter("recommended_channel", value)} language={language} />
              <FilterSelect label="Contact Frequency 30D" value={filters.contact_frequency_30d} options={data.filters.contact_frequency_30d} onChange={(value) => updateFilter("contact_frequency_30d", value)} language={language} />
            </div>
            <label className="block sm:max-w-md">
              <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Cari ID / detail alasan" : "Search ID / reason detail"}</span>
              <input
                type="search"
                value={search}
                onChange={(event) => { setSearch(event.target.value); setOffset(0); }}
                className={INPUT_CLASS}
              />
            </label>
          </section>
          <ApiState loading={decisions.loading} error={decisions.error} retry={decisions.retry} language={language} />
          <section className="overflow-hidden rounded-xl border border-[#E3E8EF] bg-white shadow-sm">
            <div className="border-b border-[#E3E8EF] p-5">
              <h3 className="font-semibold text-[#011D3F]">{isID ? "NBA Decision Table" : "NBA Decision Table"}</h3>
              <p className="mt-1 text-xs text-[#8290A1]">{formatCount(selectedTotal)} {isID ? "keputusan sesuai filter" : "matching decisions"}</p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1500px] text-left text-sm">
                <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                  <tr>{[
                    "Golden Customer ID", "Lifecycle Status", "CLV Tier",
                    "Contact Frequency 30D", "Selected Action", "Reason Code",
                    "Reason Detail", "Expected Value", "Recommended Channel",
                  ].map((label) => <th key={label} className="px-3 py-3">{label}</th>)}</tr>
                </thead>
                <tbody>
                  {(decisionData?.items || []).map((row) => (
                    <tr key={row.decision_id} className="border-t border-[#E3E8EF] hover:bg-[#F8FAFC]">
                      <td className="px-3 py-3">
                        <button type="button" onClick={() => setSelectedDecision(row)} className="font-semibold text-[#0868B2] hover:underline">
                          {row.golden_customer_id}
                        </button>
                      </td>
                      <td className="px-3 py-3">{row.lifecycle_status}</td>
                      <td className="px-3 py-3">{row.clv_tier}</td>
                      <td className="px-3 py-3">{formatCount(row.contact_frequency_30d)}</td>
                      <td className="px-3 py-3">{row.selected_action}</td>
                      <td className="px-3 py-3">{row.reason_code}</td>
                      <td className="max-w-[360px] whitespace-normal px-3 py-3">{row.reason_detail}</td>
                      <td className="px-3 py-3 tabular-nums">{row.expected_value === -1 ? "-1 (sentinel)" : formatCurrency(row.expected_value)}</td>
                      <td className="px-3 py-3">{row.recommended_channel}</td>
                    </tr>
                  ))}
                  {!decisionData?.items?.length && !decisions.loading && (
                    <tr><td colSpan={9} className="px-4 py-10 text-center text-[#8290A1]">{isID ? "Tidak ada keputusan untuk filter ini." : "No decisions match these filters."}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between gap-3 border-t border-[#E3E8EF] p-4">
              <button type="button" disabled={offset === 0 || decisions.loading} onClick={() => setOffset(Math.max(0, offset - limit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs text-[#52677F] disabled:opacity-40">{isID ? "Sebelumnya" : "Previous"}</button>
              <span className="text-xs text-[#52677F]">{Math.floor(offset / limit) + 1} / {totalPages}</span>
              <button type="button" disabled={offset + limit >= selectedTotal || decisions.loading} onClick={() => setOffset(offset + limit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs text-[#52677F] disabled:opacity-40">{isID ? "Berikutnya" : "Next"}</button>
            </div>
          </section>
          <DecisionDetail
            decision={selectedDecision}
            language={language}
            onOpenCustomer360={onOpenCustomer360}
            onOpenComplaintManagement={onOpenComplaintManagement}
          />
        </>
      )}
    </section>
  );
}
