import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(FRONTEND_DIR, "..");
const RUNTIME_FILE = path.join(__dirname, ".runtime.json");

async function waitForOk(url, timeoutMs = 45_000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

export default async function globalSetup() {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "pharma_ocr_pw_"));
  const dbPath = path.join(tmpDir, "pw_qa.db");
  const uploadDir = path.join(tmpDir, "uploads");
  const procDir = path.join(tmpDir, "processed");
  const backupDir = path.join(tmpDir, "backups");
  const fixturesDir = path.join(tmpDir, "fixtures");
  fs.mkdirSync(uploadDir, { recursive: true });
  fs.mkdirSync(procDir, { recursive: true });
  fs.mkdirSync(backupDir, { recursive: true });
  fs.mkdirSync(fixturesDir, { recursive: true });

  const pythonExe = path.join(REPO_ROOT, ".venv", "Scripts", "python.exe");

  // Generate isolated synthetic invoice fixtures via ReportLab + Pillow
  const genScript = `
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

out = Path(r"${fixturesDir.replace(/\\/g, "\\\\")}")

def make_native(inv_no, missing_batch=False):
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(45, 790, "APEX PHARMA SUPPLIES")
    c.setFont("Helvetica", 10)
    c.drawString(45, 772, "42 Pharma Park, Andheri East, Mumbai 400069")
    c.drawString(45, 756, "GSTIN: 27AAACA8821K1Z4")
    c.drawString(360, 790, f"Invoice No: {inv_no}")
    c.drawString(360, 772, "Date: 04/12/2026")
    c.drawString(360, 756, "PO Ref: PO-7781")
    xs = [45, 200, 290, 365, 420, 465, 515]
    hdrs = ["Product", "Batch", "Expiry", "Qty", "MRP", "Rate", "Amount"]
    c.rect(40, 645, 520, 82)
    c.line(40, 705, 560, 705)
    for x, h in zip(xs, hdrs):
        c.drawString(x, 712, h)
    if missing_batch:
        for x, v in zip([45, 290, 365, 420, 465, 515], ["Paracetamol 650mg", "11/2027", "10", "45.00", "30.00", "300.00"]):
            c.drawString(x, 685, v)
        c.drawString(360, 615, "Taxable Amount: 300.00")
        c.drawString(360, 595, "Grand Total: 336.00")
    else:
        r1 = ["Amoxicillin 500mg Cap", "AMX701", "11/2027", "10", "160.00", "120.00", "1200.00"]
        r2 = ["Azithromycin 250mg Tab", "AZT219", "09/2027", "5", "140.00", "100.00", "500.00"]
        for x, v in zip(xs, r1):
            c.drawString(x, 685, v)
        for x, v in zip(xs, r2):
            c.drawString(x, 660, v)
        c.drawString(360, 615, "Taxable Amount: 1700.00")
        c.drawString(360, 598, "CGST 6%: 102.00  SGST 6%: 102.00")
        c.drawString(360, 578, "Grand Total: 1904.00")
    c.save()
    return buf.getvalue()

(out / "pw_native_invoice.pdf").write_bytes(make_native("PW-NAT-101", False))
(out / "pw_missing_batch.pdf").write_bytes(make_native("PW-MISS-102", True))
(out / "pw_corrupt.pdf").write_bytes(b"%PDF-1.4 corrupted-data")

def load_font(size):
    for p in (r"C:\\Windows\\Fonts\\arial.ttf", r"C:\\Windows\\Fonts\\calibri.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()

img = Image.new("RGB", (1400, 900), "white")
d = ImageDraw.Draw(img)
d.text((60, 45), "MEDLIFE DISTRIBUTORS", fill="black", font=load_font(28))
d.text((60, 82), "GSTIN: 27AADCM4120F1Z5", fill="black", font=load_font(19))
d.text((920, 45), "Invoice No: PW-ROT-103", fill="black", font=load_font(22))
d.text((920, 80), "Date: 04/12/2026", fill="black", font=load_font(22))
cols = [(60, "Product"), (430, "HSN"), (540, "Batch"), (700, "Expiry"), (840, "Qty"), (960, "Rate"), (1140, "Amount")]
for x, lbl in cols:
    d.text((x, 195), lbl, fill="black", font=load_font(19))
row = ["Pantoprazole 40mg Tab", "3004", "PAN882", "12/2027", "10", "80.00", "800.00"]
for x, val in zip([c[0] for c in cols], row):
    d.text((x, 260), val, fill="black", font=load_font(19))
d.text((920, 390), "Grand Total: Rs 896.00", fill="black", font=load_font(28))
rot = img.rotate(90, expand=True)
rot.save(out / "pw_rotated_invoice.png", format="PNG")
`;

  execFileSync(pythonExe, ["-c", genScript], { cwd: REPO_ROOT, stdio: "inherit" });

  const backendEnv = {
    ...process.env,
    PHARMA_OCR_DATABASE_URL: `sqlite:///${dbPath.replace(/\\/g, "/")}`,
    PHARMA_OCR_UPLOAD_DIR: uploadDir,
    PHARMA_OCR_PROCESSED_DIR: procDir,
    PHARMA_OCR_BACKUP_DIR: backupDir,
    PHARMA_OCR_ENABLE_PPSTRUCTURE: "false",
    PHARMA_OCR_WARMUP_ON_STARTUP: "false",
    HF_HUB_DISABLE_XET: "1",
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK: "True",
    FLAGS_use_mkldnn: "0",
    PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT: "0",
  };

  const backendProc = spawn(
    pythonExe,
    ["-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8021"],
    { cwd: REPO_ROOT, env: backendEnv, stdio: "ignore", detached: false }
  );

  const frontendEnv = {
    ...process.env,
    VITE_API_PROXY: "http://127.0.0.1:8021",
  };
  const frontendProc = spawn(
    "cmd.exe",
    ["/c", "npx", "vite", "--host", "127.0.0.1", "--port", "5179", "--strictPort"],
    { cwd: FRONTEND_DIR, env: frontendEnv, stdio: "ignore", detached: false }
  );

  fs.writeFileSync(
    RUNTIME_FILE,
    JSON.stringify({
      tmpDir,
      fixturesDir,
      backendPid: backendProc.pid,
      frontendPid: frontendProc.pid,
    }),
    "utf-8"
  );

  await waitForOk("http://127.0.0.1:8021/api/health", 45_000);
  await waitForOk("http://127.0.0.1:5179/", 45_000);
}
