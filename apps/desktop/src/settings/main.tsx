import "@fontsource-variable/plus-jakarta-sans";
import { createRoot } from "react-dom/client";
import "../styles/base.css";
import "../styles/settings.css";
import { SettingsApp } from "./SettingsApp";

createRoot(document.getElementById("root")!).render(<SettingsApp />);
