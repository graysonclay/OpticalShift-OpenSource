import { OpticalShiftWorkspace } from "./workspace/OpticalShiftWorkspace";

/** The whole app: a title bar and the OpticalShift workspace. Everything runs on this computer. */
export function App() {
  return (
    <div className="app-shell">
      <header className="app-bar">
        <h1>OpticalShift</h1>
        <p>One picture straight on, another when you tilt the print. Colours are simulated from each spool&rsquo;s hex and TD.</p>
      </header>
      <OpticalShiftWorkspace />
    </div>
  );
}
