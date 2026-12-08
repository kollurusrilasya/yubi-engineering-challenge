import { BarChart3, Building2, FlaskConical, Gauge, Network, ReceiptText, ShieldCheck, type LucideIcon } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; title: string; blurb: string }

export const NAV: NavItem[] = [
  { to: "/", label: "Overview", icon: Gauge, title: "Executive Overview", blurb: "Assets, performance, risk and compliance at a glance." },
  { to: "/clients", label: "Clients", icon: Building2, title: "Client Portfolios", blurb: "The 50 client accounts, their suitability and holdings." },
  { to: "/simulation", label: "Simulation", icon: FlaskConical, title: "Simulation Center", blurb: "Run the two-year simulation and compare strategies." },
  { to: "/risk", label: "Risk", icon: BarChart3, title: "Risk Analytics", blurb: "Exposure, drawdown, volatility budgets and alerts." },
  { to: "/compliance", label: "Compliance", icon: ShieldCheck, title: "Compliance Monitoring", blurb: "Independent verification and the hash-chained audit trail." },
  { to: "/transactions", label: "Transactions", icon: ReceiptText, title: "Transactions & Execution", blurb: "Every executed and rejected order." },
  { to: "/architecture", label: "Architecture", icon: Network, title: "System Architecture", blurb: "How the agents, gate and verifier fit together." },
];
