import { HealthStatus } from "./components/HealthStatus";
import "./App.css";

/** Dashboard shell (M0). Upload, runs and review screens arrive in later milestones. */
export default function App() {
  return (
    <main className="shell">
      <header>
        <h1>Healthcare Document Intelligence Harness</h1>
        <p className="note">Learning project · synthetic documents only · not HIPAA compliant</p>
      </header>
      <section aria-label="System status">
        <h2>System status</h2>
        <HealthStatus />
      </section>
    </main>
  );
}
