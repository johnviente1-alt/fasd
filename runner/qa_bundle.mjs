/**
 * Generic Pre-Built Remotion Bundle QA Still Renderer (Zero Source Required)
 *
 * Reads precomputed frame list from `job.json` (`qaPlan`), renders assigned shard via
 * `@remotion/renderer`, or stitches paginated vertical contact sheets via `runner/sheets.py`.
 *
 * Usage:
 *   node runner/qa_bundle.mjs --bundle=./bundle --job=./job.json --round=r1 --shard=0/6 --gl=swangle
 *   node runner/qa_bundle.mjs --job=./job.json --round=r1 --stitch-only
 */
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const RUNNER_DIR = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(RUNNER_DIR);

function getFlag(args, prefix, fallback = null) {
  const hit = args.find((a) => a.startsWith(prefix));
  return hit ? hit.slice(prefix.length) : fallback;
}

function stitchSheets(framesDir, sheetPath) {
  const sheetsPy = path.join(RUNNER_DIR, "sheets.py");
  if (!fs.existsSync(sheetsPy)) return;
  execFileSync("python", [sheetsPy, framesDir, sheetPath, "--cols", "3", "--w", "420", "--max-per-sheet", "15"], {
    stdio: "inherit",
  });
}

async function main() {
  const args = process.argv.slice(2);
  const bundleDir = path.resolve(getFlag(args, "--bundle=", "bundle"));
  const jobPath = path.resolve(getFlag(args, "--job=", "job.json"));
  const round = getFlag(args, "--round=", "r1");
  const shardArg = getFlag(args, "--shard=", null);
  const glArg = getFlag(args, "--gl=", "swangle");
  const stitchOnly = args.includes("--stitch-only");

  const job = JSON.parse(fs.readFileSync(jobPath, "utf-8"));
  const compId = job.composition;
  const vname = job.vname || "video";
  const plan = Array.isArray(job.qaPlan) ? job.qaPlan : [];

  const rendersDir = path.join(ROOT, "renders");
  const outDir = getFlag(args, "--out-dir=", null)
    ? path.resolve(getFlag(args, "--out-dir="))
    : path.join(rendersDir, `${vname}_qa3_${round}`);
  const sheetPath = path.join(rendersDir, `${vname}_qa3_${round}.jpg`);

  if (stitchOnly) {
    console.log(`[qa-bundle] Stitching contact sheets from ${path.basename(outDir)}...`);
    stitchSheets(outDir, sheetPath);
    const stem = path.basename(sheetPath, ".jpg");
    if (fs.existsSync(rendersDir)) {
      for (const f of fs.readdirSync(rendersDir)) {
        if (f === `${stem}.jpg` || (f.startsWith(`${stem}_p`) && f.endsWith(".jpg"))) {
          fs.copyFileSync(path.join(rendersDir, f), path.join(outDir, f));
        }
      }
    }
    console.log("[qa-bundle] Stitch complete.");
    return;
  }

  let slice = plan;
  let shardLabel = "";
  if (shardArg) {
    const [si, st] = shardArg.split("/").map((x) => parseInt(x, 10));
    if (!Number.isFinite(si) || !Number.isFinite(st) || st < 1 || si < 0 || si >= st) {
      throw new Error(`Invalid --shard=${shardArg} (expected 0/6)`);
    }
    const per = Math.ceil(plan.length / st);
    slice = plan.slice(si * per, (si + 1) * per);
    shardLabel = ` [shard ${si}/${st}]`;
    fs.mkdirSync(outDir, { recursive: true });
    if (slice.length === 0) {
      console.log(`[qa-bundle]${shardLabel} 0 frames assigned; skipping.`);
      return;
    }
  } else {
    fs.rmSync(outDir, { recursive: true, force: true });
    fs.mkdirSync(outDir, { recursive: true });
  }

  console.log(`[qa-bundle]${shardLabel} Rendering ${slice.length}/${plan.length} stills (gl=${glArg})...`);

  const { openBrowser, renderStill, selectComposition } = await import("@remotion/renderer");

  let browser;
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      browser = await openBrowser("chrome", {
        gl: attempt === 1 ? glArg : "swangle",
        timeoutInMilliseconds: 60000,
      });
      break;
    } catch (e) {
      if (attempt === 2) throw e;
    }
  }

  try {
    const composition = await selectComposition({
      serveUrl: bundleDir,
      id: compId,
      puppeteerInstance: browser,
      timeoutInMilliseconds: 180000,
    });
    for (let i = 0; i < slice.length; i++) {
      const item = slice[i];
      const safeFrame = Math.min(composition.durationInFrames - 1, Math.max(0, item.frame));
      await renderStill({
        composition,
        serveUrl: bundleDir,
        output: path.join(outDir, item.fileName),
        frame: safeFrame,
        imageFormat: "jpeg",
        jpegQuality: 88,
        puppeteerInstance: browser,
        timeoutInMilliseconds: 180000,
      });
      console.log(`  [${i + 1}/${slice.length}]${shardLabel} frame ${safeFrame} (t=${Number(item.sec || 0).toFixed(2)}s)`);
    }
  } finally {
    await browser.close({ silent: true });
  }

  if (!shardArg) {
    stitchSheets(outDir, sheetPath);
  }
  console.log(`[qa-bundle]${shardLabel} Done (${slice.length} stills).`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
