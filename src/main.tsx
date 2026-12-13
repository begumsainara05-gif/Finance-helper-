import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { FinanceAuthProvider } from "./auth/FinanceAuthProvider";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <FinanceAuthProvider><App /></FinanceAuthProvider>
  </React.StrictMode>
);