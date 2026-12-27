import { useEffect, useState } from "react";
import { BookOpen, X } from "lucide-react";

// Panduan singkat per role. Isi sengaja pendek: langkah yang biasa dilakukan tiap tim.
const FLOW = {
  id: {
    intro: "Gambaran besar: Admin menyiapkan data dan model, lalu tiga tim bekerja bersamaan dari hasil analisis yang sama.",
    admin: ["Admin", ["Upload 5 CSV", "Inferensi / retrain", "Jadikan perusahaan aktif"]],
    ready: "Data siap — ketiga dashboard terisi",
    teams: [
      ["CRM", "Cek pelanggan berisiko & alasannya, segmen, lifecycle, dan keluhan.", "Churn Intelligence · Customers · Complaint Management"],
      ["Marketing", "Pilih audiens, susun campaign, ajukan persetujuan, ukur hasil.", "Next Best Offer · Retention Journey · Campaign Approval · Experiment Builder"],
      ["Sales", "Tawarkan produk cross-sell / upsell dan hubungi pelanggan prioritas.", "Sales Opportunities · RM Call Queue · Product Cross-Sell"],
    ],
    note: "Tidak ada urutan wajib. Biasanya CRM melihat pelanggan berisiko, Marketing menjadikannya campaign retensi, dan Sales menindaklanjuti peluang penjualan. Saat data baru di-upload, Admin mengulang langkahnya dan ketiga dashboard ikut diperbarui.",
  },
  en: {
    intro: "Big picture: Admin prepares data and models; the three teams then work in parallel from the same results.",
    admin: ["Admin", ["Upload 5 CSV files", "Inference / retrain", "Make company active"]],
    ready: "Data ready — all three dashboards are filled",
    teams: [
      ["CRM", "At-risk customers and reasons, segments, lifecycle, complaints.", "Churn Intelligence · Customers · Complaint Management"],
      ["Marketing", "Pick audiences, build campaigns, request approval, measure.", "Next Best Offer · Retention Journey · Campaign Approval · Experiment Builder"],
      ["Sales", "Offer cross-sell / upsell products and call priority customers.", "Sales Opportunities · RM Call Queue · Product Cross-Sell"],
    ],
    note: "There is no fixed order. When new data is uploaded, Admin repeats the steps and all dashboards update.",
  },
};

function FlowView({ isID }) {
  const f = FLOW[isID ? "id" : "en"];
  return (
    <div className="mt-4">
      <p className="text-sm text-[#5A6B80]">{f.intro}</p>
      <div className="mt-3 rounded-md border border-[#C9DDF2] bg-[#F2F8FE] p-3">
        <p className="text-xs font-semibold tracking-wide text-[#0868B2]">{f.admin[0].toUpperCase()}</p>
        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-sm text-[#011D3F]">
          {f.admin[1].map((step, i) => (
            <span key={step} className="flex items-center gap-1.5">
              {i > 0 && <span className="text-[#8290A1]">→</span>}
              <span className="rounded bg-white px-2 py-0.5 font-semibold">{step}</span>
            </span>
          ))}
        </div>
      </div>
      <p className="my-2 text-center text-xs font-semibold text-emerald-700">↓ {f.ready} ↓</p>
      <div className="grid gap-2 sm:grid-cols-3">
        {f.teams.map(([team, text, menus]) => (
          <div key={team} className="rounded-md border border-[#E3E8EF] p-3">
            <p className="text-sm font-semibold text-[#011D3F]">{team}</p>
            <p className="mt-1 text-xs text-[#172033]">{text}</p>
            <p className="mt-2 border-t border-[#EEF2F6] pt-2 text-xs text-[#5A6B80]">{menus}</p>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs text-[#5A6B80]">{f.note}</p>
    </div>
  );
}

const GUIDE = {
  Admin: {
    id: {
      intro: "Admin menyiapkan data perusahaan dan model, lalu menampilkan hasilnya ke dashboard tim.",
      steps: [
        ["Pilih atau buat perusahaan", "Di bagian atas menu Data & Model (Admin). Satu perusahaan = satu set data."],
        ["Upload 5 CSV", "customers, products, transactions, transaction_items, complaints. customers dan transactions wajib. Unduh template bila perlu. Data divalidasi otomatis (baris dobel dibuang)."],
        ["Jalankan inferensi", "Menghitung skor churn, purchase, upsell, RFM, CLV, lifecycle, dan NBA dengan model yang sedang aktif (model bawaan atau hasil retrain yang sudah diaktifkan)."],
        ["Opsional: latih ulang (retrain)", "Bila data sudah banyak berubah atau definisi diubah di Pengaturan Aturan. Tiga algoritma dibandingkan; klik \"Aktifkan\" pada model terbaik, lalu \"Jalankan inferensi dengan model baru\"."],
        ["Jadikan perusahaan aktif", "Langkah 4. Setelah muncul \"Data siap digunakan\", buka dashboard CRM, Marketing, atau Sales dari tombol yang tersedia."],
        ["Atur aturan bisnis", "Menu Pengaturan Aturan: hari churn/purchase/upsell, batas RFM, CLV, lifecycle, dan NBA. Perubahan definisi label mewajibkan latih ulang; aturan lain cukup inferensi ulang."],
      ],
    },
    en: {
      intro: "Admin prepares company data and models, then publishes the results to the team dashboards.",
      steps: [
        ["Pick or create a company", "At the top of Data & Model (Admin)."],
        ["Upload 5 CSV files", "customers and transactions are required; data is validated automatically."],
        ["Run inference", "Scores every customer with the active models."],
        ["Optional: retrain", "Compare three algorithms, activate the best one, then run inference with the new model."],
        ["Make the company active", "Step 4. When \"Data is ready\" appears, open the CRM, Marketing or Sales dashboard."],
        ["Business rules", "Rule Settings: label windows, RFM, CLV, lifecycle and NBA rules."],
      ],
    },
  },
  CRM: {
    id: {
      intro: "CRM memantau pelanggan, risiko churn, dan aksi yang disarankan untuk tiap pelanggan.",
      steps: [
        ["Customers", "Daftar semua pelanggan dengan kode RFM, segmen, band risiko churn, CLV, aksi NBA, dan rekomendasi produk. Gunakan filter untuk menyusun daftar sasaran."],
        ["Customer 360", "Klik nama pelanggan untuk melihat profil, riwayat transaksi, 3 alasan churn, skor propensity, dan rekomendasi produk."],
        ["Churn Intelligence", "Berapa pelanggan berisiko dan kenapa. Band: Rendah ≤ 30%, Sedang ≤ 50%, Tinggi ≤ 70%, Sangat tinggi > 70%."],
        ["Customer Segmentation & Lifecycle", "Jumlah pelanggan per segmen RFM dan tahap lifecycle (baru, aktif, berisiko, tidak aktif)."],
        ["CLV & Profitability, Propensity Scoring", "Nilai pelanggan dan peluang belanja lagi / belanja naik (upsell)."],
        ["Complaint Management", "Keluhan terbuka. Pelanggan dengan keluhan berat diprioritaskan untuk diselesaikan dulu."],
      ],
    },
    en: {
      intro: "CRM monitors customers, churn risk and the suggested action for each customer.",
      steps: [
        ["Customers", "All customers with RFM code, churn band, CLV, NBA action and product recommendation; filter to build target lists."],
        ["Customer 360", "Click a name for profile, transactions, churn reasons and recommendations."],
        ["Churn Intelligence", "How many customers are at risk and why."],
        ["Segmentation & Lifecycle", "Customers per RFM segment and lifecycle stage."],
        ["CLV & Propensity", "Customer value and buy-again / upsell propensity."],
        ["Complaint Management", "Open complaints; severe ones are handled first."],
      ],
    },
  },
  Marketing: {
    id: {
      intro: "Marketing menentukan sasaran, menyusun campaign, dan mengukur hasilnya.",
      steps: [
        ["Executive Overview", "Ringkasan pelanggan, pendapatan, dan risiko perusahaan yang sedang aktif."],
        ["Customers & Audience Analytics", "Saring pelanggan sasaran, mis. risiko churn tinggi + aksi Diskon retensi, dan lihat profil audiensnya."],
        ["Next Best Offer", "Aksi yang disarankan untuk tiap pelanggan beserta nilai harapannya (EV)."],
        ["Retention Journey & Campaign Approval", "Susun campaign retensi lalu ajukan dan putuskan persetujuannya."],
        ["Experiment Builder", "Atur grup treatment (dikirimi pesan) dan grup kontrol (tidak dikirimi) supaya dampak campaign bisa diukur."],
        ["Campaign Performance & Channel Analytics", "Hasil campaign dan kinerja kanal. Terisi setelah ada campaign yang berjalan di aplikasi."],
        ["Propensity Scoring", "Peluang belanja lagi dan belanja naik (upsell) per pelanggan."],
      ],
    },
    en: {
      intro: "Marketing selects targets, builds campaigns and measures results.",
      steps: [
        ["Executive Overview", "Summary for the active company."],
        ["Customers & Audience Analytics", "Filter target customers and review the audience."],
        ["Next Best Offer", "Suggested action per customer with its expected value."],
        ["Retention Journey & Campaign Approval", "Build retention campaigns and handle approvals."],
        ["Experiment Builder", "Treatment and control groups to measure impact."],
        ["Campaign Performance & Channel Analytics", "Results once campaigns have run in the app."],
        ["Propensity Scoring", "Buy-again and upsell propensity per customer."],
      ],
    },
  },
  Sales: {
    id: {
      intro: "Sales melihat penjualan, cabang, dan peluang menawarkan produk.",
      steps: [
        ["Sales Performance & Revenue Analysis", "Pendapatan, jumlah transaksi, dan tren."],
        ["Branch & Regional Intelligence", "Kinerja tiap cabang dan kota."],
        ["Sales Opportunities", "Pelanggan beserta produk yang disarankan (cross-sell atau upsell) untuk ditawarkan."],
        ["Next Best Offer & RM Call Queue", "Aksi yang disarankan dan antrean pelanggan yang perlu dihubungi."],
        ["Product Cross-Sell", "Pasangan produk yang paling sering dibeli bersama."],
        ["Revenue Forecasting", "Perkiraan pendapatan ke depan."],
      ],
    },
    en: {
      intro: "Sales tracks revenue, branches and product opportunities.",
      steps: [
        ["Sales Performance & Revenue Analysis", "Revenue, transactions and trends."],
        ["Branch & Regional Intelligence", "Performance per branch and city."],
        ["Sales Opportunities", "Customers with a suggested product to offer."],
        ["Next Best Offer & RM Call Queue", "Suggested actions and the call queue."],
        ["Product Cross-Sell", "Products most often bought together."],
        ["Revenue Forecasting", "Revenue outlook."],
      ],
    },
  },
};

const COMMON = {
  id: "Semua dashboard membaca data perusahaan yang dipilih Admin. Arahkan kursor ke label untuk melihat kode aslinya.",
  en: "All dashboards read the company selected by Admin. Hover a label to see its original code.",
};

export function UserGuideButton({ language, role, className = "" }) {
  const [open, setOpen] = useState(false);
  const isID = language !== "English";
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-1.5 text-left text-[#4B5565] transition hover:bg-[#F3F6FA] hover:text-[#0B3B78] ${className}`}
      >
        <BookOpen size={18} className="shrink-0 text-[#1455A0]" />
        <span className="text-base font-semibold leading-6">{isID ? "Panduan Penggunaan" : "User Guide"}</span>
      </button>
      {open && <UserGuideModal language={language} role={role} onClose={() => setOpen(false)} />}
    </>
  );
}

export default function UserGuideModal({ language, role, onClose }) {
  const isID = language !== "English";
  const flowTab = isID ? "Alur Umum" : "Overall Flow";
  const roles = [flowTab, ...Object.keys(GUIDE)];
  const [tab, setTab] = useState(GUIDE[role] ? role : flowTab);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const g = GUIDE[tab]?.[isID ? "id" : "en"];
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-[#011D3F]/40 p-4" onClick={onClose} role="presentation">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={isID ? "Panduan Penggunaan" : "User Guide"}
        className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl bg-white p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold tracking-widest text-[#0868B2]">{isID ? "PANDUAN PENGGUNAAN" : "USER GUIDE"}</p>
            <h2 className="mt-1 text-xl font-semibold text-[#011D3F]">AI Customer & Revenue Intelligence</h2>
          </div>
          <button type="button" onClick={onClose} aria-label={isID ? "Tutup" : "Close"} className="rounded-md p-1 text-[#5A6B80] hover:bg-[#F3F6FA]">
            <X size={18} />
          </button>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {roles.map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => setTab(r)}
              className={`rounded-full border px-3 py-1 text-sm font-semibold ${tab === r ? "border-[#0868B2] bg-[#0868B2] text-white" : "border-[#DCE3EC] text-[#011D3F] hover:border-[#0868B2]"}`}
            >
              {r}
            </button>
          ))}
        </div>

        {!g ? <FlowView isID={isID} /> : (
          <>
        <p className="mt-4 text-sm text-[#5A6B80]">{g.intro}</p>
        <ol className="mt-3 space-y-2">
          {g.steps.map(([title, text], i) => (
            <li key={title} className="flex gap-3 rounded-md border border-[#E3E8EF] p-3">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#011D3F] text-xs font-semibold text-white">{i + 1}</span>
              <div>
                <p className="text-sm font-semibold text-[#011D3F]">{title}</p>
                <p className="mt-0.5 text-sm text-[#5A6B80]">{text}</p>
              </div>
            </li>
          ))}
        </ol>
          </>
        )}
        <p className="mt-4 rounded-md bg-[#F2F8FE] px-3 py-2 text-xs text-[#0B3B6B]">{COMMON[isID ? "id" : "en"]}</p>
      </div>
    </div>
  );
}
