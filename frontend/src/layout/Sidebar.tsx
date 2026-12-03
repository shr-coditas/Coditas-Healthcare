import { NavLink } from "react-router";
import { LogoIcon } from "../icons";
import { ACTIVE_ITEMS, FUTURE_ITEMS } from "./navItems";

/** Left navigation: the built sections as links, the later ones disabled with a "Coming in Mx" tag (M2b-AC1). */
export function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-logo">
          <LogoIcon size={36} />
        </span>
        <span className="brand-name">Healthcare Document Intelligence</span>
      </div>
      <nav aria-label="Main">
        <ul className="nav-list">
          {ACTIVE_ITEMS.map((item) => (
            <li key={item.label}>
              <NavLink to={item.to ?? "/"} end={item.to === "/"} className="nav-item">
                {item.icon}
                <span>{item.label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
        <p className="nav-divider">Coming later</p>
        <ul className="nav-list">
          {FUTURE_ITEMS.map((item) => (
            <li key={item.label}>
              <span className="nav-item disabled" aria-disabled="true">
                {item.icon}
                <span>{item.label}</span>
                <span className="nav-tag">Coming in {item.milestone}</span>
              </span>
            </li>
          ))}
        </ul>
      </nav>
      <p className="sidebar-notice">Learning project · synthetic documents only · not HIPAA compliant</p>
    </aside>
  );
}
