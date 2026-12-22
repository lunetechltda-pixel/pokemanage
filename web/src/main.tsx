import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";
import { AuthGate } from "./components/AuthGate";
import { desktopBridge } from "./lib/desktop";
import { installDiagnostics } from "./lib/diag";
import { installDragScroll } from "./lib/dragScroll";
import { SheetProvider } from "./lib/sheet";
import { applyScale } from "./lib/uiScale";

installDiagnostics();
applyScale();          // a escala da interface escolhida da última vez
// O service worker é do site instalável (celular). No app de Windows ele não serve para nada (o motor já entrega um
// que se desinstala), e registrar um mantinha um processo vivo, com memória, depois de trocar para a Ultra Economia.
if (import.meta.env.PROD && !desktopBridge() && "serviceWorker" in navigator) {
  window.addEventListener("load", () => void navigator.serviceWorker.register("/sw.js", { scope: "/" }));
}

installDragScroll(document);
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthGate>
      <SheetProvider>
        <App />
      </SheetProvider>
    </AuthGate>
  </StrictMode>,
);
