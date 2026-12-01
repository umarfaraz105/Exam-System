import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { tokenStore } from "../api/client";
import { mockFetch } from "../test/helpers";
import { AuthProvider, RequireAuth } from "./AuthContext";

const me = (role: string) => ({ id: 1, name: "T", email: "t@x", role, department: "CSE", is_hod: true, is_dean: false, is_phd: false, is_principal: false });

function app(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<p>login page</p>} />
          <Route path="/admin-login" element={<p>admin login page</p>} />
          <Route path="/student" element={<p>student home</p>} />
          <Route path="/admin" element={<RequireAuth roles={["ADMIN"]}><p>admin area</p></RequireAuth>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("RequireAuth", () => {
  it("sends anonymous users to login", async () => {
    mockFetch([]);
    app("/admin");
    expect(await screen.findByText("admin login page")).toBeInTheDocument(); // admin area -> the separate admin sign-in
  });

  it("lets the right role in", async () => {
    tokenStore.set("t");
    mockFetch([[/GET \/api\/v1\/auth\/me/, me("ADMIN")]]);
    app("/admin");
    expect(await screen.findByText("admin area")).toBeInTheDocument();
  });

  it("sends a wrong role to its own home", async () => {
    tokenStore.set("t");
    mockFetch([[/GET \/api\/v1\/auth\/me/, me("STUDENT")]]);
    app("/admin");
    await waitFor(() => expect(screen.getByText("student home")).toBeInTheDocument());
    expect(screen.queryByText("admin area")).not.toBeInTheDocument();
  });

  it("drops an invalid token and returns to login", async () => {
    tokenStore.set("bad");
    mockFetch([[/GET \/api\/v1\/auth\/me/, { detail: "Invalid token" }, 401]]);
    app("/admin");
    expect(await screen.findByText("admin login page")).toBeInTheDocument();
    expect(tokenStore.get()).toBeNull();
  });
});
