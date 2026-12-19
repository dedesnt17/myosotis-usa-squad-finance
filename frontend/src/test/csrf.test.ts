import { describe, expect, it } from "vitest";
import {
  clearCsrfToken,
  getCsrfPurpose,
  getCsrfToken,
  inspectCsrfPurpose,
  readCsrfCookie,
  restoreCsrfFromCookie,
  setCsrfToken,
} from "../lib/api/csrf";
import { fakeCsrfToken, setCsrfCookie } from "./helpers";

describe("CSRF token lifecycle", () => {
  it("menyimpan token beserta purpose di memory", () => {
    const token = fakeCsrfToken("pre_auth");
    setCsrfToken(token, "pre_auth");
    expect(getCsrfToken()).toBe(token);
    expect(getCsrfPurpose()).toBe("pre_auth");

    clearCsrfToken();
    expect(getCsrfToken()).toBeNull();
    expect(getCsrfPurpose()).toBeNull();
  });

  it("mengenali purpose dari payload token tanpa mengubah token", () => {
    expect(inspectCsrfPurpose(fakeCsrfToken("pre_auth"))).toBe("pre_auth");
    expect(inspectCsrfPurpose(fakeCsrfToken("authenticated"))).toBe("authenticated");
    expect(inspectCsrfPurpose("bukan-token")).toBeNull();
  });

  it("membaca cookie dan hanya memulihkan purpose yang diminta", () => {
    const authToken = fakeCsrfToken("authenticated");
    setCsrfCookie(authToken);
    expect(readCsrfCookie()).toBe(authToken);

    expect(restoreCsrfFromCookie("pre_auth")).toBe(false);
    expect(getCsrfToken()).toBeNull();

    expect(restoreCsrfFromCookie("authenticated")).toBe(true);
    expect(getCsrfToken()).toBe(authToken);
    expect(getCsrfPurpose()).toBe("authenticated");
  });
});
