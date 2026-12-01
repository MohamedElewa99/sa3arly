// Runs dc2jsx.py with whichever Python this machine has (python3 on Linux/macOS, python or py on Windows).
import { spawnSync } from "node:child_process";

const args = ["tools/dc2jsx.py", "../design/sa3arly.dc.html", "src"];
for (const [cmd, pre] of [["python3", []], ["python", []], ["py", ["-3"]]]) {
  const probe = spawnSync(cmd, [...pre, "-c", "import sys; assert sys.version_info >= (3, 8)"], { stdio: "ignore" });
  if (probe.status !== 0) continue;
  const run = spawnSync(cmd, [...pre, ...args], { stdio: "inherit", env: { ...process.env, PYTHONUTF8: "1" } });
  process.exit(run.status ?? 1);
}
console.error("Python 3 not found: install it and make sure python3, python or py is on PATH.");
process.exit(1);
