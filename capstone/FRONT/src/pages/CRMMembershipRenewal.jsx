import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  CircleDollarSign,
  RefreshCw,
  Users,
} from "lucide-react";
import { ApiState, MetricValue } from "../components/ApiData";
import useApi from "../hooks/useApi";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";
import { CRMPage } from "./CRMDashboard";
import NbaDecisionOverview from "../components/NbaDecisionOverview";

const INPUT_CLASS =
  "w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm text-[#52677F]";

function MetricCards({ metrics, loading }) {
  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {metrics.map(({ label, definition, icon: Icon, value, unavailable }) => (
        <article
          key={label}
          className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm"
        >
          <div className="flex items-start justify-between gap-3">
            <p className="text-xs font-semibold tracking-wider text-[#5A6B80]">
              {label}
            </p>
            <Icon size={19} className="shrink-0 text-[#0868B2]" />
          </div>
          <p className="mt-5 break-words text-lg font-semibold leading-6 text-[#011D3F]">
            <MetricValue value={value} loading={loading} unavailable={unavailable} />
          </p>
          <p className="mt-2 text-xs leading-5 text-[#8290A1]">{definition}</p>
        </article>
      ))}
    </section>
  );
}

function UnavailableOutput({ title, reason }) {
  return (
    <article className="rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4">
      <p className="text-sm font-semibold text-[#011D3F]">{title}: NOT AVAILABLE</p>
      <p className="mt-1 text-xs leading-5 text-[#52677F]">{reason}</p>
    </article>
  );
}

function consentStatus(item, isID) {
  if (item.consent_record_status !== "AVAILABLE") {
    return item.consent_record_status === "AMBIGUOUS"
      ? "AMBIGUOUS"
      : "NOT AVAILABLE";
  }
  const label = (value) => value === true
    ? isID ? "Ya" : "Yes"
    : value === false
      ? isID ? "Tidak" : "No"
      : "Unknown";
  return [
    `Email: ${label(item.consent_email)}`,
    `SMS: ${label(item.consent_sms)}`,
    `WhatsApp: ${label(item.consent_whatsapp)}`,
    `Push: ${label(item.consent_push)}`,
    `Personalization: ${label(item.consent_personalization)}`,
  ].join(" · ");
}

function pageRange(total, offset, limit, isID) {
  if (total === undefined) return isID ? "Memuat..." : "Loading...";
  return `${total ? offset + 1 : 0}–${Math.min(offset + limit, total)} / ${formatCount(total)}`;
}

export default function CRMMembershipRenewal({
  language = "English",
  onOpenCustomer360,
  onOpenComplaintManagement,
}) {
  const isID = language === "Bahasa Indonesia";
  const [search, setSearch] = useState("");
  const [membershipStatus, setMembershipStatus] = useState("");
  const [expiryStart, setExpiryStart] = useState("");
  const [expiryEnd, setExpiryEnd] = useState("");
  const [opportunityFilter, setOpportunityFilter] = useState("ALL");
  const [offset, setOffset] = useState(0);
  const [historyOffset, setHistoryOffset] = useState(0);
  const limit = 25;
  const historyLimit = 25;
  const dashboard = useApi("/api/crm/membership-renewal", {
    search: search || undefined,
    membership_status: membershipStatus || undefined,
    start_date: expiryStart || undefined,
    end_date: expiryEnd || undefined,
    renewal_opportunity: opportunityFilter,
    limit,
    offset,
  });
  const history = useApi("/api/crm/membership-history", {
    search: search || undefined,
    limit: historyLimit,
    offset: historyOffset,
  });
  const summary = dashboard.data?.summary;
  const items = dashboard.data?.items || [];
  const historyItems = history.data?.items || [];
  const statusOptions = dashboard.data?.membership_status_options || [];
  const metrics = [
    {
      label: "Total Customers",
      icon: Users,
      value: formatCount(summary?.total_customers),
      definition: isID ? "Jumlah record pada crm_customers." : "Rows in crm_customers.",
    },
    {
      label: "Active Membership",
      icon: Activity,
      value: formatCount(summary?.active_memberships),
      definition: isID
        ? "Status Active menurut nilai membership_status di CRM."
        : "Active according to the CRM membership_status field.",
    },
    {
      label: "Inactive Membership",
      icon: Users,
      value: formatCount(summary?.inactive_memberships),
      definition: isID
        ? "Status Inactive tidak dianggap otomatis kedaluwarsa."
        : "Inactive status is not automatically treated as expired.",
    },
    {
      label: "Membership History Records",
      icon: Activity,
      value: formatCount(summary?.membership_history_records),
      definition: isID ? "Record aktual membership_history." : "Actual membership_history records.",
    },
    {
      label: "Expired Membership",
      icon: AlertTriangle,
      value: formatCount(summary?.expired_memberships?.value),
      unavailable: summary?.expired_memberships?.available === false,
      definition: isID
        ? "Memerlukan end_date pada record current."
        : "Requires end_date on a current record.",
    },
    {
      label: "Upcoming Expiry",
      icon: RefreshCw,
      value: formatCount(summary?.upcoming_expiry?.value),
      unavailable: summary?.upcoming_expiry?.available === false,
      definition: isID
        ? "Tanggal akhir current; tidak ada ambang reminder buatan."
        : "Recorded current end dates; no invented reminder window.",
    },
    {
      label: "Renewal Propensity",
      icon: RefreshCw,
      unavailable: true,
      definition: isID
        ? "Model dengan target renewal tervalidasi tidak tersedia."
        : "A model with a validated renewal target is unavailable.",
    },
    {
      label: "Expected Renewal Value",
      icon: CircleDollarSign,
      unavailable: true,
      definition: isID
        ? "Tidak ada output atau formula expected renewal value yang disetujui."
        : "No approved expected renewal value output or formula exists.",
    },
  ];
  const unavailableOutputs = [
    ["Renewal Opportunity", summary?.renewal_opportunity?.reason],
    ["Eligibility Status", isID
      ? "Tidak ada eligibility output atau rule configuration tervalidasi."
      : "No validated eligibility output or rule configuration exists."],
    ["Contact Policy Status", summary?.contact_policy_status?.reason],
    ["Renewal Decision", summary?.renewal_decision?.reason],
  ];
  const sourceDate = (value, recordCount) =>
    value
      ? String(value).slice(0, 10)
      : recordCount === 1
        ? "NULL (not recorded)"
        : "NOT AVAILABLE";

  return (
    <CRMPage
      language={language}
      title="Membership & Renewal"
      description={{
        id: "Pengelolaan membership berbasis record aktual. Propensity, eligibility, nilai, dan keputusan renewal tidak dibuat tanpa output model atau engine yang tervalidasi.",
        en: "Membership management from actual records. Renewal propensity, eligibility, value, and decisions are not invented without validated model or engine output.",
      }}
      sources={["nba_decisions_v2", "crm_customers", "membership_history", "customer_consents", "campaign_history", "complaints"]}
      apiConnected
    >
      <section className="space-y-4">
        <h2 className="text-xl font-semibold text-[#011D3F]">
          {isID ? "Next-Best-Action Overview" : "Next-Best-Action Overview"}
        </h2>
        <NbaDecisionOverview
          language={language}
          onOpenCustomer360={onOpenCustomer360}
          onOpenComplaintManagement={onOpenComplaintManagement}
        />
      </section>
      <section className="space-y-4">
        <h2 className="text-xl font-semibold text-[#011D3F]">
          {isID ? "Membership Overview" : "Membership Overview"}
        </h2>
        <MetricCards metrics={metrics} loading={dashboard.loading} />
        <ApiState
          loading={dashboard.loading}
          error={dashboard.error}
          retry={dashboard.retry}
          language={language}
        />
        <p className="rounded-lg border border-[#F1D6A8] bg-[#FFF8EF] p-4 text-sm leading-6 text-[#87521A]">
          {isID
            ? `Cakupan tanggal akhir membership current: ${formatCount(summary?.current_records_with_expiry)} dari ${formatCount(summary?.current_membership_records)} record. Expired memakai end_date sebelum hari ini; upcoming memakai tanggal hari ini atau sesudahnya.`
            : `Current membership expiry-date coverage: ${formatCount(summary?.current_records_with_expiry)} of ${formatCount(summary?.current_membership_records)} records. Expired uses end_date before today; upcoming uses today or later.`}
        </p>
      </section>

      <section className="space-y-4">
        <div>
          <h2 className="text-xl font-semibold text-[#011D3F]">
            {isID ? "Renewal Decision & Availability" : "Renewal Decision & Availability"}
          </h2>
          <p className="text-sm leading-6 text-[#6F8196]">
            {isID
              ? "Data consent ditampilkan per kanal dan bukan izin kontak. Tidak ada model renewal atau shared decision engine yang dapat dipakai untuk menghasilkan peluang."
              : "Consent is shown per channel and is not contact authorization. No renewal model or shared decision engine is available to produce opportunities."}
          </p>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {unavailableOutputs.map(([title, reason]) => (
            <UnavailableOutput
              key={title}
              title={title}
              reason={reason || (isID ? "Output tervalidasi tidak tersedia." : "Validated output is unavailable.")}
            />
          ))}
        </div>
        <UnavailableOutput
          title="Renewal Propensity"
          reason={summary?.renewal_propensity?.reason || "No validated renewal-target model output exists."}
        />
        <UnavailableOutput
          title="Expected Renewal Value"
          reason={summary?.expected_renewal_value?.reason || "No approved renewal-value output exists."}
        />
      </section>

      <section className="space-y-4">
        <div>
          <h2 className="text-xl font-semibold text-[#011D3F]">
            {isID ? "Filter Membership & Renewal Review" : "Membership & Renewal Review Filters"}
          </h2>
          <p className="text-sm text-[#6F8196]">
            {isID
              ? "Daftar record membership ini merupakan antrean tinjauan baca-saja, bukan daftar peluang renewal."
              : "These read-only membership records form a review list, not a renewal-opportunity list."}
          </p>
        </div>
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2 xl:grid-cols-5">
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Cari pelanggan" : "Search customer"}
            </span>
            <input
              type="search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setOffset(0);
                setHistoryOffset(0);
              }}
              placeholder={isID ? "ID atau nama" : "ID or name"}
              className={INPUT_CLASS}
            />
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Status membership" : "Membership status"}
            </span>
            <select
              value={membershipStatus}
              onChange={(event) => {
                setMembershipStatus(event.target.value);
                setOffset(0);
              }}
              className={INPUT_CLASS}
            >
              <option value="">{isID ? "Semua status" : "All statuses"}</option>
              {statusOptions.map((option) => (
                <option key={option.membership_status} value={option.membership_status}>
                  {option.membership_status || "NULL"}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Tanggal expiry mulai" : "Expiry date from"}
            </span>
            <input
              type="date"
              value={expiryStart}
              max={expiryEnd || undefined}
              onChange={(event) => {
                setExpiryStart(event.target.value);
                setOffset(0);
              }}
              className={INPUT_CLASS}
            />
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Tanggal expiry sampai" : "Expiry date to"}
            </span>
            <input
              type="date"
              value={expiryEnd}
              min={expiryStart || undefined}
              onChange={(event) => {
                setExpiryEnd(event.target.value);
                setOffset(0);
              }}
              className={INPUT_CLASS}
            />
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Output peluang renewal" : "Renewal opportunity output"}
            </span>
            <select
              value={opportunityFilter}
              onChange={(event) => {
                setOpportunityFilter(event.target.value);
                setOffset(0);
              }}
              className={INPUT_CLASS}
            >
              <option value="ALL">{isID ? "Semua status" : "All statuses"}</option>
              <option value="AVAILABLE">{isID ? "Output tersedia" : "Output available"}</option>
              <option value="NOT_AVAILABLE">{isID ? "Tidak tersedia" : "Not available"}</option>
            </select>
          </label>
        </div>
        <ApiState
          loading={dashboard.loading}
          error={dashboard.error}
          retry={dashboard.retry}
          language={language}
        />
      </section>

      <section className="space-y-4">
        <h2 className="text-xl font-semibold text-[#011D3F]">
          {isID ? "Renewal Opportunity Review" : "Renewal Opportunity Review"}
        </h2>
        <div className="overflow-x-auto rounded-xl border border-[#E3E8EF] bg-white shadow-sm">
          <table className="w-full min-w-[2250px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>
                {[
                  "Golden Customer ID",
                  "Customer",
                  "Membership Status",
                  "CRM Tier",
                  "History Tier",
                  "Membership Start Date",
                  "Expiry Date",
                  "Expiry Status",
                  "Renewal Probability",
                  "Expected Value",
                  "Eligibility Status",
                  "Consent Status by Channel",
                  "Contact Policy Status",
                  "Recommendation Reason",
                  "Renewal Decision",
                ].map((column) => <th key={column} className="px-3 py-3">{column}</th>)}
              </tr>
            </thead>
            <tbody>
              {items.length ? items.map((item) => (
                <tr key={item.customer_id} className="border-t border-[#E3E8EF] align-top">
                  <td className="px-3 py-3 font-mono text-xs">{item.golden_customer_id}</td>
                  <td className="px-3 py-3">
                    <span className="font-medium">{item.customer_name || "NOT AVAILABLE"}</span>
                    <span className="block text-xs text-[#8290A1]">{item.customer_id}</span>
                  </td>
                  <td className="px-3 py-3">{item.membership_status || "NOT AVAILABLE"}</td>
                  <td className="px-3 py-3">{item.crm_membership_tier || "NOT AVAILABLE"}</td>
                  <td className="px-3 py-3">{item.current_membership_tier || "NOT AVAILABLE"}</td>
                  <td className="px-3 py-3">{sourceDate(item.membership_start_date, item.current_record_count)}</td>
                  <td className="px-3 py-3">{sourceDate(item.expiry_date, item.current_record_count)}</td>
                  <td className="px-3 py-3">{item.expiry_status}</td>
                  <td className="px-3 py-3">{formatPercent(item.renewal_probability)}</td>
                  <td className="px-3 py-3">{formatCurrency(item.expected_renewal_value)}</td>
                  <td className="px-3 py-3">{item.eligibility_status}</td>
                  <td className="max-w-[360px] whitespace-normal px-3 py-3 text-xs" title={consentStatus(item, isID)}>
                    {consentStatus(item, isID)}
                  </td>
                  <td className="px-3 py-3">{item.contact_policy_status}</td>
                  <td className="px-3 py-3">{item.recommendation_reason || "NOT AVAILABLE"}</td>
                  <td className="px-3 py-3">{item.renewal_decision || "NOT AVAILABLE"}</td>
                </tr>
              )) : (
                <tr>
                  <td colSpan={15} className="px-4 py-10 text-center text-[#8290A1]">
                    {dashboard.loading
                      ? isID ? "Memuat record membership..." : "Loading membership records..."
                      : isID ? "Tidak ada record untuk filter ini." : "No records match these filters."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-[#52677F]">
          <span>{pageRange(dashboard.data?.total, offset, limit, isID)}</span>
          <div className="flex gap-2">
            <button type="button" disabled={offset === 0 || dashboard.loading} onClick={() => setOffset(Math.max(0, offset - limit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 disabled:opacity-50">
              {isID ? "Sebelumnya" : "Previous"}
            </button>
            <button type="button" disabled={offset + limit >= (dashboard.data?.total || 0) || dashboard.loading} onClick={() => setOffset(offset + limit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 disabled:opacity-50">
              {isID ? "Berikutnya" : "Next"}
            </button>
          </div>
        </div>
      </section>

      <section className="space-y-4">
        <div>
          <h2 className="text-xl font-semibold text-[#011D3F]">
            {isID ? "Membership History" : "Membership History"}
          </h2>
          <p className="text-sm leading-6 text-[#6F8196]">
            {isID
              ? "Perubahan dan alasan ditampilkan apa adanya. History membership tidak diklaim sebagai riwayat renewal."
              : "Changes and reason codes are shown as recorded. Membership history is not claimed as renewal history."}
          </p>
        </div>
        <ApiState
          loading={history.loading}
          error={history.error}
          retry={history.retry}
          language={language}
        />
        <div className="overflow-x-auto rounded-xl border border-[#E3E8EF] bg-white shadow-sm">
          <table className="w-full min-w-[1100px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>
                {["Golden Customer ID", "Customer", "Tier", "Effective Date", "End Date", "Current", "Change Reason"].map((column) => <th key={column} className="px-3 py-3">{column}</th>)}
              </tr>
            </thead>
            <tbody>
              {historyItems.length ? historyItems.map((item, index) => (
                <tr key={`${item.customer_id}-${item.effective_date}-${item.change_reason}-${index}`} className="border-t border-[#E3E8EF]">
                  <td className="px-3 py-3 font-mono text-xs">{item.golden_customer_id}</td>
                  <td className="px-3 py-3">
                    {item.customer_name || "NOT AVAILABLE"}
                    <span className="block text-xs text-[#8290A1]">{item.customer_id}</span>
                  </td>
                  <td className="px-3 py-3">{item.membership_tier || "NOT AVAILABLE"}</td>
                  <td className="px-3 py-3">{sourceDate(item.effective_date, 1)}</td>
                  <td className="px-3 py-3">{sourceDate(item.end_date, 1)}</td>
                  <td className="px-3 py-3">{item.is_current ? isID ? "Ya" : "Yes" : isID ? "Tidak" : "No"}</td>
                  <td className="px-3 py-3">{item.change_reason || "NOT AVAILABLE"}</td>
                </tr>
              )) : (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-[#8290A1]">
                    {history.loading ? "Loading..." : isID ? "Tidak ada riwayat untuk pencarian ini." : "No history matches this search."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-[#52677F]">
          <span>{pageRange(history.data?.total, historyOffset, historyLimit, isID)}</span>
          <div className="flex gap-2">
            <button type="button" disabled={historyOffset === 0 || history.loading} onClick={() => setHistoryOffset(Math.max(0, historyOffset - historyLimit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 disabled:opacity-50">
              {isID ? "Sebelumnya" : "Previous"}
            </button>
            <button type="button" disabled={historyOffset + historyLimit >= (history.data?.total || 0) || history.loading} onClick={() => setHistoryOffset(historyOffset + historyLimit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 disabled:opacity-50">
              {isID ? "Berikutnya" : "Next"}
            </button>
          </div>
        </div>
      </section>

      <section className="space-y-3 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <h2 className="font-semibold text-[#011D3F]">
          {isID ? "Renewal History" : "Renewal History"}
        </h2>
        <UnavailableOutput
          title="Renewal History"
          reason={summary?.renewal_history?.reason || "A dedicated renewal event source is unavailable."}
        />
      </section>
    </CRMPage>
  );
}
