// The shutter between the login and the main page: two painted doors that close, then open.
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const el = () => document.getElementById("doors");

/** Slide the doors shut over whatever is on screen. */
export function closeDoors(): Promise<void> {
  const d = el();
  if (!d || reduced()) return Promise.resolve();
  d.classList.add("show", "open");
  void d.offsetWidth;                    // start apart…
  d.classList.remove("open");            // …and slide together
  return new Promise((r) => setTimeout(r, 1550));
}

/** Slide the doors apart. The page was painted behind them while they were shut. */
export function openDoors() {
  const d = el();
  document.documentElement.classList.remove("doors-shut");
  if (!d) return;
  d.classList.add("show");
  void d.offsetWidth;
  d.classList.add("open");
  setTimeout(() => d.classList.remove("show", "open"), 1800);
}

/** Tell the next page to open the doors on arrival. */
export function arriveThroughDoors() {
  try { sessionStorage.setItem("ngis-doors", "1"); } catch { /* the page still works without them */ }
}
