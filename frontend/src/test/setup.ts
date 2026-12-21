import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { clearAuthTokens, setStoredActiveBusinessId } from "../api/client";
import i18n from "../i18n";

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  clearAuthTokens();
  setStoredActiveBusinessId(null);
  void i18n.changeLanguage("en");
});

afterEach(() => {
  cleanup();
});
