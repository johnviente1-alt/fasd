/**
 * Generic Pre-Built Remotion Bundle Shard Renderer (Zero Source Required)
 *
 * Usage:
 *   node runner/render_bundle.mjs --bundle=./bundle --job=./job.json --frames=0-99 --out=chunks/chunk_00.mp4 [--gl=swangle] [--concurrency=1] [--4k]
 */
import fs from "node:fs";
import path from "node:path";
import { renderMedia, selectComposition } from "@remotion/renderer";

function getFlag(args, prefix, fallback = null) {
  const hit = args.find((a) => a.startsWith(prefix));
  return hit ? hit.slice(prefix.length) : fallback;
}

async function main() {
  const args = process.argv.slice(2);
  const bundleDir = path.resolve(getFlag(args, "--bundle=", "bundle"));
  const jobPath = path.resolve(getFlag(args, "--job=", "job.json"));
  const outPath = path.resolve(getFlag(args, "--out=", "out.mp4"));
  const framesArg = getFlag(args, "--frames=", null);
  const gl = getFlag(args, "--gl=", "swangle");
  const concurrency = Math.max(1, parseInt(getFlag(args, "--concurrency=", "1"), 10));
  const is4k = args.includes("--4k");

  if (!fs.existsSync(bundleDir)) {
    throw new Error(`Bundle directory not found: ${bundleDir}`);
  }
  const job = JSON.parse(fs.readFileSync(jobPath, "utf-8"));
  const compId = getFlag(args, "--comp=", job.composition);

  let frameRange = null;
  if (framesArg) {
    const parts = framesArg.split("-").map((x) => parseInt(x, 10));
    if (parts.length !== 2 || !Number.isFinite(parts[0]) || !Number.isFinite(parts[1])) {
      throw new Error(`Invalid --frames=${framesArg} (expected START-END)`);
    }
    frameRange = [parts[0], parts[1]];
  }

  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  const t0 = Date.now();
  console.log(
    `[render-bundle] Selecting composition (${frameRange ? `frames ${frameRange[0]}-${frameRange[1]}` : "all frames"}, gl=${gl}, conc=${concurrency}, scale=${is4k ? 2 : 1})...`
  );

  const composition = await selectComposition({
    serveUrl: bundleDir,
    id: compId,
    chromiumOptions: { gl },
    timeoutInMilliseconds: 180000,
  });

  let lastPct = -10;
  await renderMedia({
    composition,
    serveUrl: bundleDir,
    codec: "h264",
    imageFormat: "jpeg",
    jpegQuality: 90,
    scale: is4k ? 2 : 1,
    concurrency,
    frameRange,
    overwrite: true,
    outputLocation: outPath,
    chromiumOptions: { gl },
    timeoutInMilliseconds: 180000,
    onProgress: ({ progress, renderedFrames }) => {
      const pct = Math.floor(progress * 100);
      if (pct >= lastPct + 20 || pct === 100) {
        lastPct = pct;
        console.log(`[render-bundle] ${pct}% (${renderedFrames} frames rendered)`);
      }
    },
  });

  const sec = ((Date.now() - t0) / 1000).toFixed(1);
  console.log(`[render-bundle] Finished ${path.basename(outPath)} in ${sec}s`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
