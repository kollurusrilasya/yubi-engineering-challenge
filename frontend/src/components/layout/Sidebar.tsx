import { X } from "lucide-react";
import { NavLink } from "react-router-dom";
import { Logo } from "./Logo";
import { NAV } from "./nav";

export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-black/60 lg:hidden" onClick={onClose} aria-hidden />}
      <aside
        aria-label="Primary"
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-line bg-surface transition-transform duration-200 lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-line px-5">
          <div className="flex items-center gap-3">
            <Logo />
            <div className="leading-tight">
              <div className="text-sm font-semibold tracking-tight">APMS</div>
              <div className="text-[11px] text-faint">Portfolio Management</div>
            </div>
          </div>
          <button className="rounded-md p-1 text-muted hover:text-fg lg:hidden" onClick={onClose} aria-label="Close menu">
            <X className="h-5 w-5" />
          </button>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto p-3">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={onClose}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  isActive ? "bg-brand/10 text-brand" : "text-muted hover:bg-raised hover:text-fg"
                }`
              }
            >
              <Icon className="h-4 w-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-line p-4 text-[11px] leading-relaxed text-faint">
          All market data is <span className="text-muted">synthetic</span>. Nothing here is investment advice.
        </div>
      </aside>
    </>
  );
}
