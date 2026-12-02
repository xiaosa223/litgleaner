import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { PdfEngineProvider } from "./pdf/EngineProvider";
import { loadPrefs } from "./prefs";
import "./tokens.css";
import "./styles.css";
import "./shell.css";
import "./guide.css";
import "./knowledge.css";
import "./motion.css";
import "./tailwind.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");
void loadPrefs().then(() => {
  createRoot(root).render(
    <StrictMode>
      <PdfEngineProvider>
        <App />
      </PdfEngineProvider>
    </StrictMode>,
  );
});
