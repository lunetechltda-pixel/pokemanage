import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";
import { AuthGate } from "./components/AuthGate";
import { installDiagnostics } from "./lib/diag";
import { SheetProvider } from "./lib/sheet";
import { applyScale } from "./lib/uiScale";

installDiagnostics();
applyScale();          // a escala da interface escolhida da última vez

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthGate>
      <SheetProvider>
        <App />
      </SheetProvider>
    </AuthGate>
  </StrictMode>,
);
