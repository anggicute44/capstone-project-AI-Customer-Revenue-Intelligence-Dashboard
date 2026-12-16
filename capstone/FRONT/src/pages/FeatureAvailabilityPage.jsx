import FeatureReadinessPanel from "../components/FeatureReadinessPanel";
import LocalizedContent from "../i18n/LocalizedContent";

export default function FeatureAvailabilityPage({
  language = "English",
  title,
  description,
  items,
}) {
  const isID = language === "Bahasa Indonesia";
  return (
    <LocalizedContent language={language}>
      <main className="space-y-6">
        <header>
          <p className="mb-2 text-xs font-bold tracking-widest text-[#0868B2]">
            CUSTOMER &amp; REVENUE INTELLIGENCE
          </p>
          <h1 className="text-3xl font-semibold text-[#011D3F]">{title}</h1>
          <p className="mt-2 text-sm text-[#5A6B80]">
            {isID ? description.id : description.en}
          </p>
        </header>
        <FeatureReadinessPanel
          title={isID ? "Status Fitur" : "Feature Status"}
          items={items}
          language={language}
        />
      </main>
    </LocalizedContent>
  );
}
