import { useState } from "react";
import ModuleIntro from "../components/ModuleIntro";
import { ApiState } from "../components/ApiData";
import useApi from "../hooks/useApi";
import {
  ArrowLeft,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Search,
  ShieldCheck,
  X,
} from "lucide-react";
import { formatCount, formatCurrency } from "../utils/format";
import CustomerTransactionHistory from "./CustomerTransactionHistory";
import CustomerIntelligence from "./CustomerIntelligence";
import CustomerTrace from "../components/CustomerTrace";
import IdentityReview from "../components/IdentityReview";
import RescorePanel from "../components/RescorePanel";

const EMPTY_VALUE = "Data Not Available";

// A record whose identity is still under review has no Golden ID yet; the PRV… key is only a
// provisional ID so it can still be scored. Show that plainly instead of under "Golden ID".
function isProvisional(record) {
  return ["PENDING_REVIEW", "PROVISIONAL"].includes(record?.identity_status)
    || String(record?.golden_customer_id || "").startsWith("PRV");
}

function goldenIdText(record, isID = true) {
  if (!record?.golden_customer_id) return EMPTY_VALUE;
  if (!isProvisional(record)) return record.golden_customer_id;
  return isID
    ? `Belum ada (menunggu review) · ID sementara: ${record.golden_customer_id}`
    : `Not assigned yet (awaiting review) · provisional ID: ${record.golden_customer_id}`;
}
const INPUT_CLASS =
  "w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm text-[#52677F]";

const directoryFields = [
  ["customer_id", "Customer ID"],
  ["golden_customer_id", "Golden Customer ID"],
  ["identity_status", "Identity Status"],
  ["customer_name", "Customer Name"],
  ["membership_tier", "Membership Tier"],
  ["last_transaction_branch", "Last Transaction Branch"],
  ["lifecycle_stage", "Lifecycle"],
  ["churn_risk_band", "Churn Risk Band"],
  ["churn_prob", "Stored Churn Probability"],
  ["stored_clv", "Stored CLV"],
  ["last_transaction_date", "Last Transaction"],
];

const sortFields = [
  ["customer_name", "Customer Name A–Z"],
  ["stored_clv", "Stored CLV"],
  ["historical_spending", "Historical Spending"],
  ["last_transaction_date", "Last Transaction"],
  ["churn_prob", "Stored Churn Probability"],
];

function display(value, formatter, language = "English") {
  if (value === null || value === undefined || value === "") {
    return language === "Bahasa Indonesia" ? "Data Tidak Tersedia" : EMPTY_VALUE;
  }
  if (formatter) return formatter(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function unavailableValue(language) {
  return language === "Bahasa Indonesia" ? "Data Tidak Tersedia" : EMPTY_VALUE;
}

function sourceValue(value, language) {
  if (value === undefined) return unavailableValue(language);
  if (value === null) return "NULL";
  if (value === "") return language === "Bahasa Indonesia" ? "String kosong" : "Empty string";
  return value;
}

function sourceNull(value, language) {
  if (value !== null && value !== undefined) return display(value);
  return language === "Bahasa Indonesia"
    ? "NULL (tidak tercatat)"
    : "NULL (not recorded)";
}

function consentDisplay(records, field, language) {
  const isID = language === "Bahasa Indonesia";
  if (records.length > 1) {
    return isID ? "Beberapa catatan — perlu ditinjau" : "Multiple records — review required";
  }
  if (records.length !== 1 || records[0][field] == null) {
    return isID ? "Tidak diketahui" : "Unknown";
  }
  if (records[0][field] === true) return isID ? "Diizinkan" : "Granted";
  if (records[0][field] === false) return isID ? "Tidak diizinkan" : "Not granted";
  return isID ? "Tidak diketahui" : "Unknown";
}

function maskEmail(value) {
  if (typeof value !== "string" || !value) return value;
  const at = value.lastIndexOf("@");
  if (at <= 0) return "***";
  return `${value[0]}***${value.slice(at)}`;
}

function maskPhone(value) {
  if (typeof value !== "string" || !value) return value;
  const digits = value.replace(/\D/g, "");
  if (digits.length <= 4) return "***";
  return `***${digits.slice(-4)}`;
}

function Unavailable({ language, message, title }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <div className="flex items-start gap-3 rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4">
      <ShieldCheck size={19} className="mt-0.5 shrink-0 text-[#0868B2]" />
      <div>
        <p className="font-semibold text-[#011D3F]">{title || EMPTY_VALUE}</p>
        <p className="mt-1 text-sm leading-6 text-[#52677F]">
          {isID ? message.id : message.en}
        </p>
      </div>
    </div>
  );
}

function DetailCard({ title, children, id }) {
  return (
    <section id={id} className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h2 className="mb-4 font-semibold text-[#011D3F]">{title}</h2>
      {children}
    </section>
  );
}

function DataGrid({
  items,
  language,
  columns = "grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3",
}) {
  return (
    <dl className={`grid ${columns}`}>
      {items.map(([label, value]) => (
        <div key={label} className="rounded-lg bg-[#F7F9FC] p-4">
          <dt className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
            {label}
          </dt>
          <dd className="mt-2 break-words text-sm font-semibold text-[#172033]">
            {display(value, undefined, language)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function ActivityTable({ title, fields, rows, emptyMessage, id }) {
  return (
    <section id={id} className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h3 className="font-semibold text-[#011D3F]">{title}</h3>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[560px] text-left text-sm">
          <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
            <tr>
              {fields.map(([, label]) => (
                <th key={label} className="px-4 py-3">{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows?.length ? rows.map((row, index) => (
              <tr key={row.transaction_id || row.ticket_id || `${row.interaction_type || row.membership_tier || row.product_id || "row"}-${index}`} className="border-t border-[#E3E8EF]">
                {fields.map(([key, , formatter]) => (
                  <td key={key} className="px-4 py-3">
                    {display(row[key], formatter)}
                  </td>
                ))}
              </tr>
            )) : (
              <tr>
                <td colSpan={fields.length} className="px-4 py-8 text-center text-[#8290A1]">
                  {emptyMessage}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function CustomerPrivatePanel({ customerId, language }) {
  const isID = language === "Bahasa Indonesia";
  const [revealedCustomerId, setRevealedCustomerId] = useState(null);
  const privateData = useApi(`/api/crm/customers/${encodeURIComponent(customerId)}/private`);
  const data = privateData.data || {};
  const profile = (data.profile || []).find((row) => row.customer_id === customerId) || data.profile?.[0] || {};
  const consentRecords = data.consents || [];
  const contactsRevealed = revealedCustomerId === customerId;
  const consentValue = (field) => {
    if (privateData.loading) return isID ? "Memuat..." : "Loading...";
    if (privateData.error) return unavailableValue(language);
    return consentDisplay(consentRecords, field, language);
  };
  return (
    <>
      <ApiState
        loading={privateData.loading}
        error={privateData.error}
        retry={privateData.retry}
        language={language}
      />
      <DetailCard id="customer-contact" title={isID ? "Informasi Kontak & Persetujuan" : "Contact Information & Consents"}>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-[#52677F]">
            {isID
              ? "Data kontak hanya dapat diakses role CRM; nilai ditampilkan tersamarkan secara default."
              : "Contact data is CRM-only and masked by default."}
          </p>
          <button
            type="button"
            onClick={() => setRevealedCustomerId(contactsRevealed ? null : customerId)}
            className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-semibold text-[#1455A0]"
          >
            {contactsRevealed
              ? isID ? "Samarkan kontak" : "Mask contacts"
              : isID ? "Tampilkan kontak" : "Reveal contacts"}
          </button>
        </div>
        <DataGrid
          language={language}
          items={[
            ["Email", sourceValue(contactsRevealed ? profile.email : maskEmail(profile.email), language)],
            ["Phone", sourceValue(contactsRevealed ? profile.phone : maskPhone(profile.phone), language)],
            [isID ? "Tanggal Lahir" : "Birth Date", sourceValue(profile.birth_date, language)],
            [isID ? "Jenis Kelamin" : "Gender", sourceValue(profile.gender, language)],
            [isID ? "Kota pelanggan (CRM)" : "Customer City (CRM)", sourceValue(profile.city, language)],
            [isID ? "Kanal komunikasi pilihan" : "Preferred Communication Channel", unavailableValue(language)],
            [isID ? "Status dapat dihubungi" : "Contactability Status", unavailableValue(language)],
            [isID ? "Persetujuan Email" : "Email Consent", consentValue("consent_email")],
            [isID ? "Persetujuan SMS" : "SMS Consent", consentValue("consent_sms")],
            [isID ? "Persetujuan WhatsApp" : "WhatsApp Consent", consentValue("consent_whatsapp")],
            [isID ? "Persetujuan Notifikasi Push" : "Push Notification Consent", consentValue("consent_push")],
          ]}
        />
        <p className="mt-3 text-sm text-[#52677F]">
          {isID
            ? "Kanal pilihan dan contact policy tidak tersedia; persetujuan tidak digunakan untuk menyimpulkan preferensi."
            : "Preferred channel and contact policy are unavailable; consent is not used to infer preference."}
        </p>
      </DetailCard>
      <ActivityTable
        id="customer-complaints"
        title={isID ? "Riwayat Keluhan (khusus CRM)" : "Complaint History (CRM only)"}
        fields={[
          ["opened_date", "Opened"],
          ["category", "Category"],
          ["status", "Status"],
          ["priority", "Priority"],
          ["resolved_date", "Resolved"],
        ]}
        rows={data.complaints}
        emptyMessage={isID ? "Tidak ada catatan keluhan." : "No complaint records."}
      />
      <ActivityTable
        id="customer-source-identities"
        title={isID ? "Identitas Sumber CRM" : "CRM Source Identities"}
        fields={[
          ["source_system", "Source System"],
          ["source_id", "Source ID"],
          ["registered_at", "Registered"],
        ]}
        rows={data.source_identities}
        emptyMessage={isID ? "Tidak ada identitas sumber." : "No source identities."}
      />
    </>
  );
}

function CustomerProfile({
  profile,
  customerId,
  language,
  role,
  isDemo,
  onOpenTransactions,
}) {
  const isID = language === "Bahasa Indonesia";
  const [copyResult, setCopyResult] = useState(null);
  const location = profile.location || {};
  const currentMembership = profile.current_membership_record || {};
  const membershipRecordStatus = profile.current_membership_record_status;
  const summaryCards = [
    [isID ? "Status Pelanggan" : "Customer Status", unavailableValue(language)],
    [isID ? "Status Membership" : "Membership Status", sourceValue(profile.membership_status, language)],
    [isID ? "Segmen Pelanggan" : "Customer Segment", unavailableValue(language)],
    [isID ? "Cabang Transaksi Terakhir" : "Last Transaction Branch", sourceValue(location.branch_name, language)],
    [isID ? "Tanggal Registrasi" : "Registration Date", sourceValue(profile.customer_since, language)],
    [isID ? "Status Identitas" : "Identity Status", sourceValue(profile.identity_status, language)],
  ];

  async function copyGoldenId() {
    if (!profile.golden_customer_id) {
      setCopyResult({
        goldenId: profile.golden_customer_id,
        message: isID ? "Golden ID tidak tersedia." : "Golden ID is unavailable.",
      });
      return;
    }
    try {
      if (!navigator.clipboard?.writeText) {
        setCopyResult({
          goldenId: profile.golden_customer_id,
          message: isID
            ? "Clipboard tidak tersedia di browser ini."
            : "Clipboard is unavailable in this browser.",
        });
        return;
      }
      await navigator.clipboard.writeText(profile.golden_customer_id);
      setCopyResult({
        goldenId: profile.golden_customer_id,
        message: isID ? "Golden ID berhasil disalin." : "Golden ID copied.",
      });
    } catch {
      setCopyResult({
        goldenId: profile.golden_customer_id,
        message: isID
          ? "Golden ID gagal disalin; salin secara manual."
          : "Could not copy the Golden ID; copy it manually.",
      });
    }
  }

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
              {isID ? "Profil Pelanggan" : "Customer Profile"}
            </p>
            <h2 className="mt-1 text-xl font-semibold text-[#011D3F]">
              {display(profile.customer_name, undefined, language)}
            </h2>
            <p className="mt-1 text-sm text-[#52677F]">
              {isID ? "Profil baca-saja berdasarkan Golden Customer ID." : "Read-only profile keyed by Golden Customer ID."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-[#EDF4FA] px-3 py-1.5 text-xs font-semibold text-[#1455A0]">
              {profile.identity_status === "PROVISIONAL"
                ? isID ? "ID Sementara" : "Provisional ID"
                : display(profile.identity_status)}
            </span>
            <button
              type="button"
              onClick={copyGoldenId}
              className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-semibold text-[#1455A0]"
            >
              {isID ? "Salin Golden ID" : "Copy Golden ID"}
            </button>
          </div>
        </div>
        <p role="status" aria-live="polite" className="mt-2 min-h-5 text-xs text-[#52677F]">
          {copyResult?.goldenId === profile.golden_customer_id
            ? copyResult.message
            : ""}
        </p>
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {summaryCards.map(([label, value]) => (
            <div key={label} className="rounded-lg border border-[#E8EDF3] bg-[#F7F9FC] p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
              <p className="mt-2 break-words text-sm font-semibold text-[#172033]">
                {display(value, undefined, language)}
              </p>
            </div>
          ))}
        </div>
        <nav aria-label={isID ? "Aksi profil" : "Profile actions"} className="mt-4 flex flex-wrap gap-4 text-sm font-semibold text-[#1455A0]">
          <a href={role === "CRM" && !isDemo ? "#customer-source-identities" : "#customer-profile-identity"}>
            {isID ? "Lihat detail identitas" : "View Identity Details"}
          </a>
          <a href="#customer-membership-history">{isID ? "Lihat riwayat membership" : "View Membership History"}</a>
          <button type="button" onClick={onOpenTransactions} className="text-left">
            {isID ? "Lihat transaksi pelanggan" : "View Customer Transactions"}
          </button>
          {role === "CRM" && !isDemo && (
            <a href="#customer-contact">{isID ? "Lihat detail persetujuan" : "View Consent Details"}</a>
          )}
        </nav>
      </section>

      <DetailCard title={isID ? "Informasi Dasar" : "Basic Information"}>
        <DataGrid
          language={language}
          items={[
            ["Golden Customer ID", isProvisional(profile) ? goldenIdText(profile, isID) : sourceValue(profile.golden_customer_id, language)],
            [isID ? "ID Pelanggan Asli" : "Original Customer ID", sourceValue((profile.linked_customer_ids || [profile.customer_id]).join(", "), language)],
            [isID ? "Nama Pelanggan" : "Customer Name", sourceValue(profile.customer_name, language)],
            [isID ? "Status Pelanggan" : "Customer Status", unavailableValue(language)],
            [isID ? "Tipe Pelanggan" : "Customer Type", unavailableValue(language)],
            [isID ? "Tanggal Registrasi" : "Registration Date", sourceValue(profile.customer_since, language)],
            [isID ? "Terakhir Diperbarui" : "Last Updated", unavailableValue(language)],
          ]}
        />
        <p className="mt-3 text-sm text-[#52677F]">
          {isID
            ? "Status pelanggan umum, tipe pelanggan, dan waktu pembaruan tidak tersedia pada sumber. Status membership ditampilkan terpisah."
            : "Generic customer status, customer type, and update timestamp are absent from the source. Membership status is shown separately."}
        </p>
      </DetailCard>

      <DetailCard title={isID ? "Nilai Akun dari Data CRM" : "CRM Account Values"}>
        <p className="mb-4 text-sm text-[#52677F]">
          {isID
            ? "Nilai berikut dibaca dari kolom customer CRM dan ditampilkan apa adanya; aturan membership atau nilai tidak dihitung ulang."
            : "These values come from the CRM customer record and are displayed as recorded; membership and value rules are not recalculated."}
        </p>
        <DataGrid
          language={language}
          items={[
            [
              isID ? "Total Spend Tercatat CRM" : "CRM Recorded Total Spend",
              profile.crm_recorded_total_spend == null
                ? unavailableValue(language)
                : formatCurrency(profile.crm_recorded_total_spend),
            ],
            [
              isID ? "Loyalty Points" : "Loyalty Points",
              profile.loyalty_points == null
                ? unavailableValue(language)
                : formatCount(profile.loyalty_points),
            ],
            [
              isID ? "Aturan Validitas Membership (sumber)" : "Membership Validity Rule (source)",
              sourceValue(profile.validity_rule, language),
            ],
            [
              isID ? "Catatan Tier Asli CRM" : "Source CRM Tier Note",
              sourceValue(profile.tier_note, language),
            ],
          ]}
        />
      </DetailCard>

      <CustomerTrace customerId={customerId} language={language} />

      {role === "CRM" && !isDemo ? (
        <CustomerPrivatePanel customerId={customerId} language={language} />
      ) : (
        <Unavailable
          title={isID ? "Kontak & persetujuan dibatasi" : "Contact & consent data restricted"}
          language={language}
          message={{
            id: "Hanya role CRM yang diizinkan mengakses data kontak dan consent. Data tidak diminta atau ditampilkan untuk role ini.",
            en: "Only the CRM role is authorized to access contact and consent data. No such data is requested or displayed for this role.",
          }}
        />
      )}

      <DetailCard title={isID ? "Lokasi Cabang Teramati" : "Observed Branch Location"}>
        <p className="mb-4 text-sm text-[#52677F]">
          {isID
            ? "Lokasi berasal dari cabang pada transaksi selesai terbaru; ini bukan alamat tempat tinggal pelanggan. Schema cabang tidak memiliki provinsi atau negara."
            : "Location is the branch on the latest completed transaction; it is not the customer's residence. The branch schema has no province or country fields."}
        </p>
        <DataGrid
          language={language}
          items={[
            ["Branch ID", sourceValue(location.branch_id, language)],
            ["Branch Name", sourceValue(location.branch_name, language)],
            ["City", sourceValue(location.city, language)],
            ["Province", unavailableValue(language)],
            ["Region", sourceValue(location.region, language)],
            ["Country", unavailableValue(language)],
            [isID ? "Alamat Cabang" : "Branch Address", sourceValue(location.address, language)],
          ]}
        />
      </DetailCard>

      <DetailCard title={isID ? "Informasi Membership" : "Membership Information"}>
        <DataGrid
          language={language}
          items={[
            ["Membership ID", unavailableValue(language)],
            [isID ? "Tipe Membership" : "Membership Type", sourceValue(profile.membership_tier, language)],
            [isID ? "Status Membership" : "Membership Status", sourceValue(profile.membership_status, language)],
            [
              isID ? "Tanggal Mulai Membership" : "Membership Start Date",
              membershipRecordStatus === "AVAILABLE"
                ? sourceValue(currentMembership.membership_start, language)
                : unavailableValue(language),
            ],
            [
              isID ? "Tanggal Berakhir Membership" : "Membership Expiry Date",
              membershipRecordStatus === "AVAILABLE"
                ? sourceNull(currentMembership.membership_end, language)
                : unavailableValue(language),
            ],
            [isID ? "Tanggal Renewal Terakhir" : "Last Renewal Date", unavailableValue(language)],
          ]}
        />
        {membershipRecordStatus === "AMBIGUOUS" && (
          <p role="status" className="mt-3 text-sm text-[#87521A]">
            {isID
              ? "Terdapat lebih dari satu riwayat yang ditandai current; tanggal membership aktif tidak dipilih otomatis."
              : "Multiple history rows are marked current; no active membership dates were selected automatically."}
          </p>
        )}
        <p className="mt-3 text-sm text-[#52677F]">
          {isID
              ? "Sumber renewal khusus dan tanggal renewal terakhir tidak tersedia. Riwayat membership tidak ditafsirkan sebagai riwayat renewal."
              : "No dedicated renewal source or last renewal date is available. Membership history is not interpreted as renewal history."}
        </p>
      </DetailCard>

      <DetailCard title={isID ? "Klasifikasi Pelanggan" : "Customer Classification"}>
        <DataGrid
          language={language}
          items={[
            [isID ? "Segmen Pelanggan" : "Customer Segment", unavailableValue(language)],
            [isID ? "Tahap Siklus Hidup" : "Customer Lifecycle Stage", unavailableValue(language)],
            [isID ? "Tingkat Nilai Pelanggan" : "Customer Value Tier", unavailableValue(language)],
            [isID ? "Sumber Akuisisi" : "Customer Acquisition Source", unavailableValue(language)],
          ]}
        />
        <p className="mt-3 text-sm text-[#52677F]">
          {isID
            ? "Segmentasi, lifecycle, value tier, dan sumber akuisisi tidak dibuat dari asumsi."
            : "Segment, lifecycle, value tier, and acquisition source are not inferred."}
        </p>
      </DetailCard>

      <DetailCard id="customer-profile-identity" title={isID ? "Akun & Identitas" : "Account & Identity Information"}>
        <DataGrid
          language={language}
          items={[
            ["Golden Customer ID", isProvisional(profile) ? goldenIdText(profile, isID) : sourceValue(profile.golden_customer_id, language)],
            ["Canonical Customer ID", unavailableValue(language)],
            ["Original Customer ID", sourceValue((profile.linked_customer_ids || [profile.customer_id]).join(", "), language)],
            ["Source Systems", sourceValue(profile.source_systems?.join(", "), language)],
            [isID ? "Status Resolusi Identitas" : "Identity Resolution Status", sourceValue(profile.identity_status, language)],
            [isID ? "Jumlah Identitas Tertaut" : "Linked Identities Count", sourceValue(profile.linked_identities_count, language)],
            [isID ? "Tanggal Resolusi Terakhir" : "Last Identity Resolution Date", unavailableValue(language)],
            [isID ? "Waktu Pembuatan Golden ID Sementara" : "Provisional Golden ID Created At", sourceValue(profile.golden_customer_id_created_at, language)],
          ]}
        />
        <p className="mt-3 text-sm text-[#52677F]">
          {isID
            ? "Golden ID adalah kunci profil ini. Transaksi, belanja, komplain, dan interaksi dijumlahkan dari semua ID CRM yang tertaut; consent memakai aturan opt-out menang."
            : "The Golden ID keys this profile. Transactions, spending, complaints and interactions are summed over every linked CRM ID; consent uses opt-out wins."}
          {profile.model_scores_customer_id && (isID
            ? ` Skor model (churn, CLV, RFM, NBA) masih dari ID utama ${profile.model_scores_customer_id} sampai proses identitas & model berikutnya.`
            : ` Model scores (churn, CLV, RFM, NBA) still come from the primary ID ${profile.model_scores_customer_id} until the next identity & model run.`)}
        </p>
      </DetailCard>

      <LinkedSources sources={profile.linked_sources || []} language={language} />
    </div>
  );
}

const LINK_DECISION = {
  SAME_PERSON: ["orang yang sama", "same person"],
  DIFFERENT_PERSON: ["orang berbeda", "different person"],
};

function LinkedSources({ sources, language }) {
  const isID = language === "Bahasa Indonesia";
  const automatic = sources.filter((s) => s.link_type === "AUTOMATIC").length;
  const reviewed = sources.filter((s) => s.link_type === "REVIEW").length;
  return (
    <DetailCard id="customer-linked-sources" title={isID ? "Sumber yang Tertaut" : "Linked Sources"}>
      <p className="mb-3 text-sm text-[#52677F]">
        {isID
          ? `${sources.length} record dari sistem sumber membentuk Golden ID ini: ${automatic} tertaut otomatis, ${reviewed} lewat review manual.`
          : `${sources.length} source records make up this Golden ID: ${automatic} linked automatically, ${reviewed} via manual review.`}
      </p>
      <div className="overflow-x-auto rounded-lg border border-[#E3E8EF]">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-[#F7F9FC] text-xs uppercase text-[#5A6B80]">
            <tr>
              <th className="px-3 py-2">{isID ? "Sistem" : "System"}</th>
              <th className="px-3 py-2">{isID ? "ID record" : "Record ID"}</th>
              <th className="px-3 py-2">{isID ? "Nama di sumber" : "Source name"}</th>
              <th className="px-3 py-2">{isID ? "Cara tertaut" : "How linked"}</th>
              <th className="px-3 py-2">{isID ? "Detail" : "Detail"}</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((source) => (
              <tr key={`${source.source_system}-${source.source_record_id}`} className="border-t border-[#E3E8EF] align-top">
                <td className="px-3 py-2 font-semibold">{source.source_system}</td>
                <td className="px-3 py-2 font-mono text-xs">{source.source_record_id}</td>
                <td className="px-3 py-2">{source.name || EMPTY_VALUE}</td>
                <td className="px-3 py-2">
                  {source.link_type === "REVIEW" ? (
                    <span className="rounded-full bg-[#FFF3E8] px-2.5 py-1 text-xs font-semibold text-[#B45309]">{isID ? "Review manual" : "Manual review"}</span>
                  ) : (
                    <span className="rounded-full bg-[#E8F5EF] px-2.5 py-1 text-xs font-semibold text-[#16805D]">{isID ? "Otomatis" : "Automatic"}</span>
                  )}
                </td>
                <td className="px-3 py-2 text-xs text-[#52677F]">
                  {source.link_type === "REVIEW" && source.review
                    ? `${source.review.review_id} · ${(LINK_DECISION[source.review.decision] || [source.review.decision, source.review.decision])[isID ? 0 : 1]} · ${String(source.review.decided_at || "").slice(0, 10)}${source.review.reviewer ? ` · ${source.review.reviewer}` : ""}`
                    : `${source.match_method || EMPTY_VALUE}${source.match_confidence != null ? ` · ${isID ? "keyakinan" : "confidence"} ${Number(source.match_confidence).toFixed(2)}` : ""}${source.matched_on ? ` · ${source.matched_on}` : ""}`}
                </td>
              </tr>
            ))}
            {!sources.length && (
              <tr><td colSpan={5} className="px-3 py-4 text-center text-[#8290A1]">{isID ? "Belum ada sumber yang tertaut (identitas masih ditinjau)." : "No linked sources yet (identity still under review)."}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </DetailCard>
  );
}

function CustomerProfileTab({
  profile,
  intelligence,
  rescore,
  onRescored,
  customerId,
  language,
  role,
  isDemo,
  onOpenTransactions,
}) {
  const isID = language === "Bahasa Indonesia";
  const [interactionOffset, setInteractionOffset] = useState(0);
  const [membershipOffset, setMembershipOffset] = useState(0);
  const interactionLimit = 50;
  const membershipLimit = 20;
  const prefix = `/api/crm/customers/${encodeURIComponent(customerId)}`;
  const memberships = useApi(`${prefix}/membership-history`, {
    limit: membershipLimit,
    offset: membershipOffset,
  });
  const interactions = useApi(`${prefix}/interactions`, {
    limit: interactionLimit,
    offset: interactionOffset,
  });
  const interactionRows = interactions.data?.items || [];
  const membershipRows = memberships.data?.items || [];
  const interactionCount = interactions.data?.total || 0;
  const membershipCount = memberships.data?.total || 0;

  return (
    <div className="space-y-5">
      <ApiState
        loading={memberships.loading || interactions.loading}
        error={memberships.error || interactions.error}
        retry={() => { memberships.retry(); interactions.retry(); }}
        language={language}
      />
      <CustomerProfile
        profile={profile}
        customerId={customerId}
        language={language}
        role={role}
        isDemo={isDemo}
        onOpenTransactions={onOpenTransactions}
      />
      <RescorePanel
        goldenCustomerId={profile.golden_customer_id}
        rescore={rescore}
        status={profile.rescore_status}
        linkedIds={profile.linked_customer_ids || []}
        role={role}
        language={language}
        onDone={onRescored}
      />
      <DetailCard title={isID ? "Ringkasan Nilai & Aktivitas" : "Value & Activity Summary"}>
        <DataGrid
          language={language}
          items={[
            ["Completed Transactions", profile.completed_transactions],
            ["Historical Spending", profile.historical_spending == null ? null : formatCurrency(profile.historical_spending)],
            ["Average Transaction Value", profile.average_transaction_value == null ? null : formatCurrency(profile.average_transaction_value)],
            ["Last Transaction", profile.last_transaction_date],
            ["Last Transaction Branch", profile.last_transaction_branch],
          ]}
        />
      </DetailCard>
      <DetailCard title="Customer Intelligence">
        <DataGrid
          language={language}
          items={[
            [profile.rescore_status?.status === "RESCORED" ? "CLV (Golden ID)" : "Stored CLV", profile.stored_clv == null ? null : formatCurrency(profile.stored_clv)],
            ["Revenue Contribution", profile.revenue_contribution == null ? null : `${(Number(profile.revenue_contribution) * 100).toFixed(4)}%`],
            ["Stored Recency", profile.stored_recency == null ? null : `${formatCount(profile.stored_recency)} days`],
            ["Stored Frequency", profile.stored_frequency == null ? null : formatCount(profile.stored_frequency)],
            ["Stored Monetary", profile.stored_monetary == null ? null : formatCurrency(profile.stored_monetary)],
            [isID ? "Band risiko churn" : "Churn risk band", profile.churn_risk_band],
            ["Stored Churn Probability", profile.churn_prob == null ? null : `${(Number(profile.churn_prob) * 100).toFixed(2)}%`],
            ["RFM Segments", intelligence.rfm_segments?.reason],
            ["Lifecycle Stage", intelligence.customer_lifecycle?.reason],
          ]}
        />
      </DetailCard>
      <ActivityTable
        id="customer-membership-history"
        title={isID ? "Riwayat Membership" : "Membership History"}
        fields={[
          ["membership_tier", "Tier"],
          ["membership_start", "Start Date"],
          ["membership_end", "End Date"],
          ["is_current", "Current"],
          ["change_reason", "Change Reason"],
        ]}
        rows={membershipRows}
        emptyMessage={isID ? "Tidak ada riwayat membership." : "No membership history."}
      />
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-[#8290A1]">
          {formatCount(membershipCount)} {isID ? "catatan membership" : "membership records"}
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={membershipOffset === 0 || memberships.loading}
            onClick={() => setMembershipOffset((value) => Math.max(0, value - membershipLimit))}
            className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40"
          >
            {isID ? "Sebelumnya" : "Previous"}
          </button>
          <button
            type="button"
            disabled={membershipOffset + membershipRows.length >= membershipCount || memberships.loading}
            onClick={() => setMembershipOffset((value) => value + membershipLimit)}
            className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40"
          >
            {isID ? "Berikutnya" : "Next"}
          </button>
        </div>
      </div>
      <DetailCard title={isID ? "Campaign & Interaksi Digital" : "Campaign & Digital Interactions"}>
        <ActivityTable
          fields={[
            ["interaction_type", "Type"],
            ["interaction_date", "Date"],
            ["activity", "Activity"],
            ["channel", "Channel"],
            ["responded", "Responded"],
            ["converted", "Converted"],
          ]}
          rows={interactionRows}
          emptyMessage={isID ? "Tidak ada interaksi tercatat." : "No recorded interactions."}
        />
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" disabled={interactionOffset === 0 || interactions.loading} onClick={() => setInteractionOffset((value) => Math.max(0, value - interactionLimit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">{isID ? "Sebelumnya" : "Previous"}</button>
          <button type="button" disabled={interactionOffset + interactionRows.length >= interactionCount || interactions.loading} onClick={() => setInteractionOffset((value) => value + interactionLimit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">{isID ? "Berikutnya" : "Next"}</button>
        </div>
      </DetailCard>
      <DataGrid
        language={language}
        items={[
          ["Renewal Eligibility", intelligence.renewal_eligibility?.reason],
          ["Product Eligibility", intelligence.product_eligibility?.reason],
          ["Recommended Action", intelligence.recommended_action?.reason],
        ]}
      />
    </div>
  );
}

function Customer360Detail({ customer, language, role, isDemo, onBack, onClose }) {
  const isID = language === "Bahasa Indonesia";
  const profilePath = `/api/crm/customers/by-golden-id/${encodeURIComponent(customer.golden_customer_id)}/profile`;
  const detail = useApi(profilePath);
  const [activeTab, setActiveTab] = useState("profile");
  const profile = detail.data?.profile || {};
  // The page is keyed by Golden ID; CRM-level panels use the primary CRM record of that Golden ID.
  const customerId = profile.primary_customer_id || customer.customer_id;
  const linkedIds = profile.linked_customer_ids || [customerId];
  const intelligence = detail.data?.intelligence || {};

  return (
    <div className="space-y-6">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex items-center gap-2 text-sm font-semibold text-[#1455A0]"
      >
        <ArrowLeft size={17} />
        {isID ? "Kembali ke Customer Directory" : "Back to Customer Directory"}
      </button>
      <ModuleIntro
        language={language}
        eyebrow="CUSTOMER 360"
        title={profile.customer_name || customer.customer_name || EMPTY_VALUE}
        description={{
          id: `Golden ID ${customer.golden_customer_id} · ID CRM ${linkedIds.join(", ")} · Data mengikuti batas akses role ${role}.`,
          en: `Golden ID ${customer.golden_customer_id} · CRM ID ${linkedIds.join(", ")} · Data follows the ${role} role access boundary.`,
        }}
        actions={
          <button type="button" onClick={onClose} aria-label={isID ? "Tutup detail" : "Close details"} className="rounded-lg border border-[#DCE3EC] bg-white p-2 text-[#52677F]">
            <X size={19} />
          </button>
        }
      />
      <ApiState
        loading={detail.loading}
        error={detail.error}
        retry={detail.retry}
        language={language}
      />
      {detail.data && (
        <>
          <div role="tablist" aria-label={isID ? "Tab Customer 360" : "Customer 360 tabs"} className="flex flex-wrap gap-2 border-b border-[#E3E8EF]">
            <button
              type="button"
              role="tab"
              id="customer-profile-tab-label"
              aria-selected={activeTab === "profile"}
              aria-controls="customer-profile-tab"
              onClick={() => setActiveTab("profile")}
              className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === "profile" ? "border-[#1455A0] text-[#1455A0]" : "border-transparent text-[#718198]"}`}
            >
              {isID ? "Profil Pelanggan" : "Customer Profile"}
            </button>
            <button
              type="button"
              role="tab"
              id="customer-transactions-tab-label"
              aria-selected={activeTab === "transactions"}
              aria-controls="customer-transactions-tab"
              onClick={() => setActiveTab("transactions")}
              className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === "transactions" ? "border-[#1455A0] text-[#1455A0]" : "border-transparent text-[#718198]"}`}
            >
              {isID ? "Riwayat Transaksi" : "Transaction History"}
            </button>
            <button
              type="button"
              role="tab"
              id="customer-intelligence-tab-label"
              aria-selected={activeTab === "intelligence"}
              aria-controls="customer-intelligence-tab"
              onClick={() => setActiveTab("intelligence")}
              className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === "intelligence" ? "border-[#1455A0] text-[#1455A0]" : "border-transparent text-[#718198]"}`}
            >
              {isID ? "Propensity & Rekomendasi" : "Propensity & Recommendations"}
            </button>
          </div>
          {activeTab === "profile" ? (
            <section id="customer-profile-tab" role="tabpanel" aria-labelledby="customer-profile-tab-label">
              <CustomerProfileTab
                profile={profile}
                intelligence={intelligence}
                rescore={detail.data.rescore}
                onRescored={detail.retry}
                customerId={customerId}
                language={language}
                role={role}
                isDemo={isDemo}
                onOpenTransactions={() => setActiveTab("transactions")}
              />
            </section>
          ) : activeTab === "transactions" ? (
            <section id="customer-transactions-tab" role="tabpanel" aria-labelledby="customer-transactions-tab-label">
              <CustomerTransactionHistory
                goldenCustomerId={customer.golden_customer_id}
                language={language}
              />
            </section>
          ) : (
            <section id="customer-intelligence-tab" role="tabpanel" aria-labelledby="customer-intelligence-tab-label">
              <CustomerIntelligence
                goldenCustomerId={customer.golden_customer_id}
                language={language}
                role={role}
                onRescored={detail.retry}
              />
            </section>
          )}
        </>
      )}
    </div>
  );
}

function Customer360ByGoldenId({
  goldenCustomerId,
  language,
  role,
  isDemo,
  onClose,
}) {
  const request = useApi(
    `/api/crm/customers/by-golden-id/${encodeURIComponent(goldenCustomerId)}/profile`,
  );
  const customer = request.data?.profile;
  if (!customer) {
    return (
      <ApiState
        loading={request.loading}
        error={request.error}
        retry={request.retry}
        language={language}
      />
    );
  }
  return (
    <Customer360Detail
      customer={customer}
      language={language}
      role={role}
      isDemo={isDemo}
      onBack={onClose}
      onClose={onClose}
    />
  );
}

export default function Customer360Directory({
  language = "English",
  role = "Marketing",
  isDemo = false,
  initialGoldenCustomerId = null,
  onInitialCustomerClose,
}) {
  const isID = language === "Bahasa Indonesia";
  const [query, setQuery] = useState("");
  const [membershipTier, setMembershipTier] = useState("");
  const [branchId, setBranchId] = useState("");
  const [churnBand, setChurnBand] = useState("");
  const [lifecycleStage, setLifecycleStage] = useState("");
  const [rfmSegment, setRfmSegment] = useState("");
  const [identityStatus, setIdentityStatus] = useState("");
  const [sortKey, setSortKey] = useState("customer_name");
  const [sortAscending, setSortAscending] = useState(true);
  const [page, setPage] = useState(1);
  const [selectedCustomer, setSelectedCustomer] = useState(null);
  const [targetGoldenCustomerId, setTargetGoldenCustomerId] = useState(
    initialGoldenCustomerId,
  );
  const pageSize = 10;
  const directory = useApi("/api/crm/customers", {
    search: query,
    membership_tier: membershipTier,
    branch_id: branchId,
    churn_risk_band: churnBand || undefined,
    lifecycle_stage: lifecycleStage || undefined,
    rfm_segment: rfmSegment || undefined,
    identity_status: identityStatus || undefined,
    sort_by: sortKey,
    sort_order: sortAscending ? "asc" : "desc",
    limit: pageSize,
    offset: (page - 1) * pageSize,
  });
  const rows = directory.data?.items || [];
  const options = directory.data?.filter_options || {};
  const total = directory.data?.total || 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  if (targetGoldenCustomerId) {
    return (
      <Customer360ByGoldenId
        goldenCustomerId={targetGoldenCustomerId}
        language={language}
        role={role}
        isDemo={isDemo}
        onClose={() => {
          setTargetGoldenCustomerId(null);
          onInitialCustomerClose?.();
        }}
      />
    );
  }

  if (selectedCustomer) {
    return (
      <Customer360Detail
        customer={selectedCustomer}
        language={language}
        role={role}
        isDemo={isDemo}
        onBack={() => setSelectedCustomer(null)}
        onClose={() => setSelectedCustomer(null)}
      />
    );
  }

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="CUSTOMER INTELLIGENCE"
        title="Customers"
        description={{
          id: "Cari, filter, dan buka Customer 360. Semua role melihat identitas dan ringkasan non-kontak; data kontak, consent, dan keluhan dibatasi untuk CRM.",
          en: "Search, filter, and open Customer 360. All roles see identities and non-contact summaries; contact, consent, and complaint data are restricted to CRM.",
        }}
      />
      <IdentityReview language={language} role={role} onChanged={directory.retry} />
      <ApiState
        loading={directory.loading}
        error={directory.error}
        retry={directory.retry}
        language={language}
      />
      <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <label className="relative xl:col-span-1">
            <span className="sr-only">{isID ? "Cari pelanggan" : "Search customer"}</span>
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#8290A1]" />
            <input
              type="search"
              value={query}
              onChange={(event) => { setQuery(event.target.value); setPage(1); }}
              placeholder={isID ? "Cari Customer..." : "Search Customer..."}
              className="w-full rounded-md border border-[#DCE3EC] py-2.5 pl-9 pr-3 text-sm outline-none focus:border-[#0868B2]"
            />
          </label>
          <label>
            <span className="sr-only">{isID ? "Membership" : "Membership"}</span>
            <select value={membershipTier} onChange={(event) => { setMembershipTier(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua Membership" : "All Membership Tiers"}</option>
              {(options.membership_tiers || []).map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">{isID ? "Cabang transaksi terakhir" : "Last transaction branch"}</span>
            <select value={branchId} onChange={(event) => { setBranchId(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua Cabang" : "All Branches"}</option>
              {(options.branches || []).map((branch) => <option key={branch.branch_id} value={branch.branch_id}>{branch.branch_name}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">{isID ? "Band risiko churn" : "Churn risk band"}</span>
            <select value={churnBand} onChange={(event) => { setChurnBand(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua Band Risiko Churn" : "All Churn Risk Bands"}</option>
              {(options.churn_risk_bands || []).map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">Lifecycle</span>
            <select value={lifecycleStage} onChange={(event) => { setLifecycleStage(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua Lifecycle" : "All Lifecycle Stages"}</option>
              {(options.lifecycle_stages || []).map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">{isID ? "Segmen RFM" : "RFM segment"}</span>
            <select value={rfmSegment} onChange={(event) => { setRfmSegment(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua Segmen RFM" : "All RFM Segments"}</option>
              {(options.rfm_segments || []).map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">{isID ? "Status Golden ID" : "Golden ID status"}</span>
            <select value={identityStatus} onChange={(event) => { setIdentityStatus(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua Status Golden ID" : "All Golden ID Statuses"}</option>
              <option value="PENDING_REVIEW">{isID ? "PENDING — perlu cek manual" : "PENDING — needs manual review"}</option>
              <option value="RESOLVED_MANUAL">{isID ? "Sudah diputuskan manual" : "Resolved manually"}</option>
            </select>
          </label>
          <label>
            <span className="sr-only">{isID ? "Urutkan pelanggan" : "Sort customers"}</span>
            <select value={sortKey} onChange={(event) => { setSortKey(event.target.value); setPage(1); }} className={INPUT_CLASS}>
              {sortFields.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <button
            type="button"
            onClick={() => setSortAscending((current) => !current)}
            className="inline-flex items-center justify-center gap-2 rounded-md border border-[#DCE3EC] px-3 py-2.5 text-sm font-semibold text-[#52677F]"
          >
            <ArrowUpDown size={15} />
            {sortAscending ? (isID ? "Urutan naik" : "Ascending") : (isID ? "Urutan turun" : "Descending")}
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1100px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>{directoryFields.map(([field, label]) => <th key={label} className="px-4 py-3">{isID ? ({
                customer_id: "ID Pelanggan",
                golden_customer_id: "Golden Customer ID",
                identity_status: "Status Identitas",
                customer_name: "Nama Pelanggan",
                membership_tier: "Tingkat Membership",
                last_transaction_branch: "Cabang Transaksi Terakhir",
                lifecycle_stage: "Lifecycle",
                churn_risk_band: "Band Risiko Churn",
                churn_prob: "Probabilitas Churn Tersimpan",
                stored_clv: "CLV Tersimpan",
                last_transaction_date: "Transaksi Terakhir",
              })[field] || label : label}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((customer) => (
                <tr key={customer.customer_id} className="border-t border-[#E3E8EF] hover:bg-[#F8FAFC]">
                  {directoryFields.map(([field]) => (
                    <td key={field} className="px-4 py-3">
                      {field === "customer_name" ? (
                        <button type="button" onClick={() => setSelectedCustomer(customer)} className="font-semibold text-[#0868B2] hover:underline">
                          {customer.customer_name}
                        </button>
                      ) : field === "golden_customer_id" && isProvisional(customer) ? (
                        <div>
                          <div className="font-semibold text-[#B54708]">{isID ? "Belum ada" : "Not assigned"}</div>
                          <div className="text-xs text-[#52677F]">{isID ? "menunggu review" : "awaiting review"}</div>
                          <div className="text-xs text-[#52677F]">{isID ? "ID sementara: " : "provisional ID: "}{customer.golden_customer_id}</div>
                        </div>
                      ) : field === "identity_status" ? display(customer.identity_status)
                        : field === "stored_clv" ? formatCurrency(customer[field])
                        : field === "churn_prob" ? customer[field] == null ? EMPTY_VALUE : `${(Number(customer[field]) * 100).toFixed(2)}%`
                          : field === "completed_transactions" ? formatCount(customer[field])
                            : display(customer[field])}
                    </td>
                  ))}
                </tr>
              ))}
              {!rows.length && !directory.loading && (
                <tr>
                  <td colSpan={directoryFields.length} className="px-4 py-12 text-center text-[#8290A1]">
                    {isID ? "Tidak ada customer record untuk filter ini." : "No customer records match these filters."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E3E8EF] pt-3">
          <p className="text-xs text-[#8290A1]">{formatCount(total)} {isID ? "pelanggan" : "customers"}</p>
          <div className="flex items-center gap-2">
            <button type="button" aria-label="Previous page" disabled={page <= 1 || directory.loading} onClick={() => setPage((current) => Math.max(1, current - 1))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40"><ChevronLeft size={16} /></button>
            <span className="text-xs text-[#52677F]">{page} / {totalPages}</span>
            <button type="button" aria-label="Next page" disabled={page >= totalPages || directory.loading} onClick={() => setPage((current) => Math.min(totalPages, current + 1))} className="rounded-md border border-[#DCE3EC] p-2 disabled:opacity-40"><ChevronRight size={16} /></button>
          </div>
        </div>
      </section>
      <p className="text-xs leading-5 text-[#8290A1]">
        {isID
          ? "Sumber: hasil.duckdb (crm_customers, transactions, churn_predictions, clv_results, lifecycle_results, rfm_results). Band risiko churn mengikuti churn_model.json: LOW ≤ 0,3 · MEDIUM 0,3–0,5 · HIGH 0,5–0,7 · VERY_HIGH > 0,7 (sama di semua halaman)."
          : "Sources: hasil.duckdb (crm_customers, transactions, churn_predictions, clv_results, lifecycle_results, rfm_results). Churn risk bands follow churn_model.json: LOW ≤ 0.3 · MEDIUM 0.3–0.5 · HIGH 0.5–0.7 · VERY_HIGH > 0.7 (the same on every page)."}
      </p>
    </div>
  );
}
