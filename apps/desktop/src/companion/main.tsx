import "@fontsource-variable/plus-jakarta-sans";
import { createRoot } from "react-dom/client";
import "../styles/base.css";
import "../styles/companion.css";
import { Companion } from "./Companion";

createRoot(document.getElementById("root")!).render(<Companion />);
