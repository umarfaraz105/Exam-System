import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { mockFetch } from "../test/helpers";
import { AdminLogin, Login } from "./Login";

const app = (path: string) => render(
  <MemoryRouter initialEntries={[path]}><AuthProvider><Routes>
    <Route path="/login" element={<Login />} /><Route path="/admin-login" element={<AdminLogin />} />
    <Route path="/student" element={<p>student home</p>} /><Route path="/admin" element={<p>admin home</p>} />
  </Routes></AuthProvider></MemoryRouter>,
);
const me = { id: 3, name: "S", email: "s@x", role: "STUDENT", department: "CSE", is_hod: false, is_dean: false, is_phd: false, is_principal: false };

describe("Login", () => {
  it("offers exactly Staff, HOD, Faculty and Student (no admin) and requires a choice", async () => {
    const calls = mockFetch([]);
    app("/login");
    const roles = screen.getAllByRole("radio").map((r) => (r.closest("label") as HTMLElement).textContent);
    expect(roles).toEqual(["Staff", "HOD", "Faculty", "Student"]);
    await userEvent.type(screen.getByLabelText("College email or SRN"), "1KE23CS001");
    await userEvent.type(screen.getByLabelText("Password"), "pw");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose who you are signing in as");
    expect(calls).toHaveLength(0);
  });

  it("sends the chosen portal and follows the redirect", async () => {
    const calls = mockFetch([
      [/POST \/api\/v1\/auth\/login/, { access_token: "t", token_type: "bearer", role: "STUDENT", redirect: "/student" }],
      [/GET \/api\/v1\/auth\/me/, me],
    ]);
    app("/login");
    await userEvent.click(screen.getByLabelText("Student"));
    await userEvent.type(screen.getByLabelText("SRN"), "1KE23CS001");
    await userEvent.type(screen.getByLabelText("Password"), "pw");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByText("student home")).toBeInTheDocument();
    expect(JSON.parse(calls[0].init!.body as string)).toEqual({ email: "1KE23CS001", password: "pw", portal: "student" });
  });

  it("admin page shows the locked state", async () => {
    mockFetch([[/POST \/api\/v1\/auth\/login/, { detail: "Account locked after too many failed attempts. Try again in 15 minute(s)." }, 423]]);
    app("/admin-login");
    expect(screen.getByText("Route: /admin-login")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Admin ID"), "a@x");
    await userEvent.type(screen.getByLabelText("Password"), "bad");
    await userEvent.click(screen.getByRole("button", { name: "Enter dashboard" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Account locked");
    expect(alert).toHaveTextContent("15 minute");
  });
});
