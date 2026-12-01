import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { mockFetch } from "../test/helpers";
import { AdminLogin, Login } from "./Login";

const app = (path: string) => render(
  <MemoryRouter initialEntries={[path]}><AuthProvider><Routes>
    <Route path="/login" element={<Login />} /><Route path="/admin-login" element={<AdminLogin />} />
    <Route path="/student" element={<p>student home</p>} /><Route path="/faculty" element={<p>faculty home</p>} />
  </Routes></AuthProvider></MemoryRouter>,
);
const me = { id: 3, name: "S", email: "s@x", role: "STUDENT", department: "CSE", is_hod: false, is_dean: false, is_phd: false, is_principal: false };
const ok = (role: string, redirect: string) => [
  [/POST \/api\/v1\/auth\/login/, { access_token: "t", token_type: "bearer", role, redirect }],
  [/GET \/api\/v1\/auth\/me/, me],
] as [RegExp, unknown, number?][];
const body = (calls: { init?: RequestInit }[]) => JSON.parse(calls[0].init!.body as string);

async function signIn(role: string, id: string) {
  await userEvent.click(screen.getByLabelText(role));
  const field = screen.getByLabelText(role === "Student" ? "SRN" : "College email");
  await userEvent.type(field, id);
  await userEvent.type(screen.getByLabelText("Password"), "pw");
  await userEvent.click(screen.getByRole("button", { name: "Login" }));
}

describe("Login: field text per role (change 4)", () => {
  it("no role selected: College email or SRN", () => {
    mockFetch([]); app("/login");
    const f = screen.getByLabelText("College email or SRN");
    expect(f).toHaveAttribute("placeholder", "e.g. 02FE24BCS001 or name@kletech.ac.in");
    expect(screen.getByText("Sign in with your KLE Tech email or SRN and password.")).toBeInTheDocument();
  });
  it.each(["Staff", "HOD", "Faculty"])("%s: College email", async (role) => {
    mockFetch([]); app("/login");
    await userEvent.click(screen.getByLabelText(role));
    expect(screen.getByLabelText("College email")).toHaveAttribute("placeholder", "name@kletech.ac.in");
    expect(screen.getByText("Sign in with your KLE Tech email and password.")).toBeInTheDocument();
  });
  it("Student: SRN", async () => {
    mockFetch([]); app("/login");
    await userEvent.click(screen.getByLabelText("Student"));
    expect(screen.getByLabelText("SRN")).toHaveAttribute("placeholder", "e.g. 02FE24BCS001");
    expect(screen.getByText("Sign in with your SRN and password.")).toBeInTheDocument();
  });
});

describe("Login: what is sent (change 4)", () => {
  it("student: a non-college email shows no domain error and is sent trimmed, case unchanged", async () => {
    const calls = mockFetch(ok("STUDENT", "/student")); app("/login");
    await userEvent.click(screen.getByLabelText("Student"));
    const f = screen.getByLabelText("SRN");
    await userEvent.type(f, "  John@Gmail.com ");
    await userEvent.tab();
    expect(f).toHaveAttribute("aria-invalid", "false");
    expect(screen.queryByText(/@kletech\.ac\.in, for example/)).toBeNull();
    await userEvent.type(screen.getByLabelText("Password"), "pw");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByText("student home")).toBeInTheDocument();
    expect(body(calls)).toEqual({ email: "John@Gmail.com", password: "pw", portal: "student" });
  });
  it.each([["  02fe24bcs001 ", "02FE24BCS001"], ["02fe24bcs417", "02FE24BCS417"]])("student SRN %j is sent as %s", async (typed, sent) => {
    const calls = mockFetch(ok("STUDENT", "/student")); app("/login");
    await userEvent.click(screen.getByLabelText("Student"));
    await userEvent.type(screen.getByLabelText("SRN"), typed);
    await userEvent.type(screen.getByLabelText("Password"), "pw");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByText("student home")).toBeInTheDocument();
    expect(body(calls).email).toBe(sent);
  });
  it("faculty: a non-college email still shows the domain error", async () => {
    mockFetch([]); app("/login");
    await userEvent.click(screen.getByLabelText("Faculty"));
    await userEvent.type(screen.getByLabelText("College email"), "name@gmail.com");
    await userEvent.tab();
    expect(screen.getByLabelText("College email")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(/Use your college email ending in @kletech\.ac\.in/)).toBeInTheDocument();
  });
  it("no role selected: no domain error", async () => {
    mockFetch([]); app("/login");
    const f = screen.getByLabelText("College email or SRN");
    await userEvent.type(f, "name@gmail.com");
    await userEvent.tab();
    expect(f).toHaveAttribute("aria-invalid", "false");
  });
  it("faculty email is sent trimmed and never upper-cased", async () => {
    const calls = mockFetch(ok("FACULTY", "/faculty")); app("/login");
    await signIn("Faculty", "  Faculty10@Demo.edu ");
    expect(await screen.findByText("faculty home")).toBeInTheDocument();
    expect(body(calls)).toEqual({ email: "Faculty10@Demo.edu", password: "pw", portal: "faculty" });
  });
});

describe("Login: branding (change 1) and identical errors", () => {
  it("shows the mark at the top of the card, then the text wordmark when the image fails", () => {
    mockFetch([]); app("/login");
    const img = screen.getByAltText("ExamGuard");
    expect(img).toHaveAttribute("src", "/brand/examguard-logo.png");
    const card = img.closest("div.rounded-2xl") as HTMLElement;
    expect(card.firstElementChild).toBe(img); // above the "Sign in" heading
    fireEvent.error(img);
    expect(screen.queryByAltText("ExamGuard")).toBeNull();
    expect(within(card).getByText("ExamGuard")).toBeInTheDocument();
  });
  it("KLE logo has a descriptive alt text", () => {
    mockFetch([]); app("/login");
    expect(screen.getByAltText("KLE Technological University logo")).toBeInTheDocument();
  });
  it("admin page: KLE logo and mark, no shield tile, route pill kept", () => {
    mockFetch([]); app("/admin-login");
    expect(screen.getByAltText("KLE Technological University logo")).toBeInTheDocument();
    expect(screen.getByAltText("ExamGuard")).toBeInTheDocument();
    const card = screen.getByAltText("ExamGuard").closest("div.rounded-2xl") as HTMLElement;
    expect(card.querySelector("path[d^='M12 22s8-4 8-10V5']")).toBeNull(); // no shield tile inside the card (the left panel keeps its own feature icon)
    expect(screen.getByText("Route: /admin-login")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Administrator Portal" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enter dashboard" })).toBeInTheDocument();
  });
  it("shows the same text for a wrong password and a wrong portal", async () => {
    const texts: string[] = [];
    for (let i = 0; i < 2; i++) {
      mockFetch([[/POST \/api\/v1\/auth\/login/, { detail: "Invalid credentials" }, 401]]);
      const { unmount } = app("/login");
      await signIn("Staff", "x@kletech.ac.in");
      texts.push((await screen.findByRole("alert")).textContent ?? "");
      unmount();
    }
    expect(texts[0]).toBe(texts[1]);
    expect(texts[0]).toContain("Invalid credentials");
    expect(texts[0]).not.toContain("selected role");
  });
});
