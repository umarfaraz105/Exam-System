import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";

/** The exam cycle (academic year) every admin screen works on. Chosen once in the header, kept for the session. */
const KEY = "exam.cycle"; // stores academic year (backward compat)
const KEY_CYCLE_ID = "exam.cycleId"; // stores cycle ID (new)
export const DEFAULT_YEAR = "2025-26";

interface CycleInfo {
  id: number;
  academic_year: string;
  term: string;
  status: "OPEN" | "CLOSED" | "ARCHIVED";
  created_at: string | null;
  closed_at: string | null;
}

interface Ctx {
  year: string; // backward compatibility - academic_year of current cycle
  years: string[]; // backward compatibility - unique academic years
  cycles: CycleInfo[];
  currentCycle: CycleInfo | null; // the actual selected cycle
  setYear: (y: string) => void; // backward compatibility - selects first matching cycle
  setCycleById: (id: number) => void; // new - select by cycle ID
  refreshCycles: () => void; // reload cycle list from server (call after create/close/archive)
}

const CycleCtx = createContext<Ctx | null>(null);

/** Current academic year as "YYYY-YY" (a year starts in June). */
export function currentAcademicYear(d = new Date()): string {
  const start = d.getMonth() >= 5 ? d.getFullYear() : d.getFullYear() - 1;
  return `${start}-${String((start + 1) % 100).padStart(2, "0")}`;
}

export function CycleProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [cycles, setCycles] = useState<CycleInfo[]>([]);
  const [cycleId, setCycleIdState] = useState<number | null>(() => {
    const stored = sessionStorage.getItem(KEY_CYCLE_ID);
    return stored ? parseInt(stored, 10) : null;
  });
  
  const setCycleById = useCallback((id: number) => {
    sessionStorage.setItem(KEY_CYCLE_ID, String(id));
    setCycleIdState(id);
    // Also update old key for backward compat
    const cycle = cycles.find((c) => c.id === id);
    if (cycle) {
      sessionStorage.setItem(KEY, cycle.academic_year);
    }
  }, [cycles]);
  
  const setYear = useCallback((y: string) => {
    // Backward compat: find first OPEN cycle with this year, or first cycle with this year
    const openCycle = cycles.find((c) => c.academic_year === y && c.status === "OPEN");
    const anyCycle = cycles.find((c) => c.academic_year === y);
    const targetCycle = openCycle || anyCycle;
    if (targetCycle) {
      setCycleById(targetCycle.id);
    } else {
      sessionStorage.setItem(KEY, y);
    }
  }, [cycles, setCycleById]);

  const loadCycles = useCallback(() => {
    api<{ cycles: CycleInfo[] }>("/cycles/accessible")
      .then((r) => {
        setCycles(r.cycles);
        
        // Determine initial cycle selection
        const storedId = sessionStorage.getItem(KEY_CYCLE_ID);
        const storedYear = sessionStorage.getItem(KEY);
        
        // Priority: stored cycle ID > first OPEN cycle > first cycle > fallback to current year
        let initialCycle: CycleInfo | null = null;
        
        if (storedId) {
          initialCycle = r.cycles.find((c) => c.id === parseInt(storedId, 10)) || null;
        }
        
        if (!initialCycle) {
          // Try stored year, prefer OPEN cycles
          if (storedYear) {
            initialCycle = r.cycles.find((c) => c.academic_year === storedYear && c.status === "OPEN") ||
                          r.cycles.find((c) => c.academic_year === storedYear) ||
                          null;
          }
        }
        
        if (!initialCycle) {
          // No stored selection, pick first OPEN or first available
          initialCycle = r.cycles.find((c) => c.status === "OPEN") || r.cycles[0] || null;
        }
        
        if (initialCycle) {
          setCycleIdState(initialCycle.id);
          sessionStorage.setItem(KEY_CYCLE_ID, String(initialCycle.id));
          sessionStorage.setItem(KEY, initialCycle.academic_year);
        }
      })
      .catch(() => {
        // Fallback to old behavior if new endpoint fails
        setCycles([]);
        setCycleIdState(null);
      });
  }, []);

  const refreshCycles = useCallback((selectNewId?: number) => {
    api<{ cycles: CycleInfo[] }>("/cycles/accessible")
      .then((r) => {
        setCycles(r.cycles);
        // If a specific new cycle was just created, switch to it
        if (selectNewId) {
          const target = r.cycles.find((c) => c.id === selectNewId);
          if (target) {
            setCycleIdState(target.id);
            sessionStorage.setItem(KEY_CYCLE_ID, String(target.id));
            sessionStorage.setItem(KEY, target.academic_year);
          }
        } else {
          // After close/archive: if the current cycle is gone or no longer OPEN,
          // switch to the first remaining OPEN cycle
          const currentStored = sessionStorage.getItem(KEY_CYCLE_ID);
          const stillExists = currentStored && r.cycles.find((c) => c.id === parseInt(currentStored, 10));
          if (!stillExists) {
            const firstOpen = r.cycles.find((c) => c.status === "OPEN") || r.cycles[0] || null;
            if (firstOpen) {
              setCycleIdState(firstOpen.id);
              sessionStorage.setItem(KEY_CYCLE_ID, String(firstOpen.id));
              sessionStorage.setItem(KEY, firstOpen.academic_year);
            }
          }
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => { loadCycles(); }, [user, loadCycles]);

  const currentCycle = useMemo(() => {
    return cycles.find((c) => c.id === cycleId) || null;
  }, [cycles, cycleId]);

  const year = currentCycle?.academic_year || DEFAULT_YEAR;

  const years = useMemo(() => {
    // Return unique academic years for backward compat
    const uniqueYears = [...new Set(cycles.map((c) => c.academic_year))];
    return uniqueYears.sort().reverse();
  }, [cycles]);

  const value = useMemo(
    () => ({
      year,
      years: years.length ? years : [year],
      cycles,
      currentCycle,
      setYear,
      setCycleById,
      refreshCycles,
    }),
    [year, years, cycles, currentCycle, setYear, setCycleById, refreshCycles]
  );

  return <CycleCtx.Provider value={value}>{children}</CycleCtx.Provider>;
}

/** Outside a provider (unit tests of single screens) the default year is used. */
export function useCycle(): Ctx {
  return (
    useContext(CycleCtx) ?? {
      year: DEFAULT_YEAR,
      years: [DEFAULT_YEAR],
      cycles: [],
      currentCycle: null,
      setYear: () => undefined,
      setCycleById: () => undefined,
      refreshCycles: () => undefined,
    }
  );
}
