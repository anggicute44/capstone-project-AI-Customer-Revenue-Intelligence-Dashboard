import {
  Activity,
  BrainCircuit,
  ClipboardCheck,
  FlaskConical,
  Gauge,
  ChartNoAxesCombined,
  CircleDollarSign,
  Database,
  Lightbulb,
  LayoutDashboard,
  Megaphone,
  MessageSquare,
  Package,
  PhoneCall,
  PieChart,
  Receipt,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Target,
  Users,
  Wallet,
} from "lucide-react";

export const roles = ["Marketing", "CRM", "Sales", "Product"];

const marketingSections = [
  {
    label: "Shared",
    items: [
      { name: "Executive Overview", icon: LayoutDashboard },
      { name: "Customers", icon: Users },
      { name: "Ask the Data", icon: MessageSquare },
      { name: "Branch & Regional Intelligence", icon: ChartNoAxesCombined },
    ],
  },
  {
    label: "Marketing",
    items: [
      { name: "Retention Journey", icon: Megaphone },
      { name: "Campaign Performance", icon: Activity },
      { name: "Audience Analytics", icon: Users },
      { name: "Channel Analytics", icon: ChartNoAxesCombined },
      { name: "Next Best Offer", icon: Target },
      { name: "Campaign Approval", icon: ClipboardCheck },
      { name: "Experiment Builder", icon: FlaskConical },
      { name: "Propensity Scoring", icon: Gauge },
    ],
  },
  {
    label: "System",
    items: [
      { name: "Data Operations", icon: Database },
      { name: "AI Governance", icon: BrainCircuit },
      { name: "Audit & Logs", icon: ShieldCheck },
      { name: "Settings", icon: Settings },
    ],
  },
];

const crmSections = [
  {
    label: "Shared",
    items: [
      { name: "Executive Overview", icon: LayoutDashboard },
      { name: "Customers", icon: Users },
      { name: "Ask the Data", icon: MessageSquare },
      { name: "Branch & Regional Intelligence", icon: ChartNoAxesCombined },
    ],
  },
  {
    label: "CRM",
    items: [
      { name: "Customer Segmentation", icon: PieChart },
      { name: "Customer Lifecycle", icon: Activity },
      { name: "Churn Intelligence", icon: BrainCircuit },
      { name: "CLV & Profitability", icon: Wallet },
      { name: "Membership & Renewal", icon: Target },
      // "Decision Approval" (CRM approving and executing NBA contacts itself) is retired from the menu:
      // contacts run through Marketing's campaign flow, which has the control group.
      { name: "Propensity Scoring", icon: Gauge },
      { name: "Complaint Management", icon: ShieldCheck },
      { name: "Identity Resolution", icon: ShieldCheck },
    ],
  },
  {
    label: "System",
    items: [
      { name: "Data Operations", icon: Database },
      { name: "AI Governance", icon: BrainCircuit },
      { name: "Audit & Logs", icon: ShieldCheck },
      { name: "Settings", icon: Settings },
    ],
  },
];

const salesSections = [
  {
    label: "Shared",
    items: [
      { name: "Executive Overview", icon: LayoutDashboard },
      { name: "Customers", icon: Users },
      { name: "Ask the Data", icon: MessageSquare },
      { name: "Branch & Regional Intelligence", icon: ChartNoAxesCombined },
    ],
  },
  {
    label: "Sales",
    items: [
      { name: "Sales Performance", icon: Receipt },
      { name: "Revenue Analysis", icon: CircleDollarSign },
      { name: "Sales Opportunities", icon: Lightbulb },
      { name: "Next Best Offer", icon: Target },
      { name: "RM Call Queue", icon: PhoneCall },
      { name: "Product Cross-Sell", icon: ShoppingCart },
      { name: "Revenue Forecasting", icon: CircleDollarSign },
    ],
  },
  {
    label: "System",
    items: [
      { name: "Data Operations", icon: Database },
      { name: "AI Governance", icon: BrainCircuit },
      { name: "Audit & Logs", icon: ShieldCheck },
      { name: "Settings", icon: Settings },
    ],
  },
];

const productSections = [
  {
    label: "Shared",
    items: [
      { name: "Executive Overview", icon: LayoutDashboard },
      { name: "Customers", icon: Users },
      { name: "Ask the Data", icon: MessageSquare },
      { name: "Branch & Regional Intelligence", icon: ChartNoAxesCombined },
    ],
  },
  {
    label: "Product",
    items: [
      { name: "Product Performance", icon: Activity },
      { name: "Product Portfolio", icon: Package },
      { name: "Product Catalog", icon: Package },
      { name: "Product Analysis", icon: PieChart },
      { name: "Product Affinity", icon: ShoppingCart },
      { name: "Product Eligibility", icon: ShieldCheck },
      { name: "Product Insights", icon: Lightbulb },
    ],
  },
  {
    label: "System",
    items: [
      { name: "Data Operations", icon: Database },
      { name: "AI Governance", icon: BrainCircuit },
      { name: "Audit & Logs", icon: ShieldCheck },
      { name: "Settings", icon: Settings },
    ],
  },
];

export const roleConfigurations = {
  Marketing: {
    sections: marketingSections,
    defaultPage: "Retention Journey",
    implemented: true,
  },
  CRM: {
    sections: crmSections,
    defaultPage: "Customer Segmentation",
    implemented: true,
  },
  Sales: {
    sections: salesSections,
    defaultPage: "Sales Performance",
    implemented: true,
  },
  Product: {
    sections: productSections,
    defaultPage: "Product Performance",
    implemented: true,
  },
};

export function dashboardPageFor(role, requestedPage) {
  const roleConfig = roleConfigurations[role];
  if (!roleConfig) return "Executive Overview";
  const availablePages = roleConfig.sections.flatMap((section) =>
    section.items.map((item) => item.name),
  );
  return availablePages.includes(requestedPage)
    ? requestedPage
    : roleConfig.defaultPage;
}
