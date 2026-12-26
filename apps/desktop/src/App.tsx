import { Dashboard } from "./components/Dashboard";
import { HudOverlay } from "./components/HudOverlay";

export default function App() {
  const params = new URLSearchParams(window.location.search);
  const isHud = params.get("window") === "hud";
  return isHud ? <HudOverlay /> : <Dashboard />;
}
