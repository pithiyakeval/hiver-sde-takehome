import { cpSync, existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";

const root = process.cwd();
const dist = process.env.NEXT_DIST_DIR || ".next";
const standalone = join(root, dist, "standalone");
if (!existsSync(standalone)) throw new Error("Next.js standalone output is missing. Run next build first.");
const staticTarget = join(standalone, dist, "static");
mkdirSync(staticTarget, { recursive: true });
cpSync(join(root, dist, "static"), staticTarget, { recursive: true });
if (existsSync(join(root, "public"))) cpSync(join(root, "public"), join(standalone, "public"), { recursive: true });
