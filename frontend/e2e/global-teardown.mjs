import { execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const RUNTIME_FILE = path.join(__dirname, ".runtime.json");

function killTree(pid) {
  if (!pid) return;
  try {
    execSync(`taskkill /PID ${pid} /T /F`, { stdio: "ignore" });
  } catch {
    // ignore if already exited
  }
}

export default async function globalTeardown() {
  if (!fs.existsSync(RUNTIME_FILE)) return;
  const data = JSON.parse(fs.readFileSync(RUNTIME_FILE, "utf-8"));
  killTree(data.frontendPid);
  killTree(data.backendPid);
  await new Promise((r) => setTimeout(r, 600));
  try {
    fs.rmSync(data.tmpDir, { recursive: true, force: true });
  } catch {
    // best-effort cleanup
  }
  fs.unlinkSync(RUNTIME_FILE);
}
