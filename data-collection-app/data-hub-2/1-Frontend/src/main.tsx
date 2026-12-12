import React from "react";
import ReactDOM from "react-dom/client";

import { Home } from "./components/5-Pages/01-Home/Home";
import "./theme/tokens.css";
import "./styles/global.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Home />
  </React.StrictMode>,
);
